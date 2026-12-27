--[[
    SquadChatter - Ashita v4 addon
    Part of the "Tale Keeper" kit for FFXI Forever (XI Forever Offline).

    What it does:
      * requests the Windows app and bridge once when the add-on loads
      * watches your chat log + a few game events (zone, level, kills ...)
      * appends them as JSON lines to  bridge\outbox.jsonl
      * reads lines the Python bridge writes to  bridge\inbox.txt
        and prints them in your chat log as party chat, e.g.  (Kade) Stay behind me.

    All thinking (Ollama, scripts, memory) happens in squadchatter_bridge.py.
    No sockets. Plain files. Standard LuaJIT + Ashita v4 APIs only.
--]]

addon.name    = 'squadchatter';
addon.author  = 'Eric Tapia / 35 Mill Interactive';
addon.version = '4.3.5';
addon.desc    = 'Extras pack for XI Forever 0.4.22 squad chat: linkshell, guests, scenes. Party lines stay with Forever when its squad chat is on.';
addon.link    = '';

local bit = require('bit');
local ok_common = pcall(require, 'common');   -- Ashita helper lib (harmless if missing)
local ok_chat, chat = pcall(require, 'chat'); -- Ashita colour helpers for our own status lines

---------------------------------------------------------------------------
-- State
---------------------------------------------------------------------------
local sc = {
    enabled      = true,
    debug        = false,
    out_buf      = {},        -- JSON lines waiting to be written (flushed from d3d_present, never from text_in)
    out_count    = 0,
    defeat_seq   = 0,
    in_count     = 0,
    in_offset    = 0,
    last_in_poll = 0,
    last_flush   = 0,
    last_state   = 0,
    last_inbox_t = nil,
    status_wait  = nil,       -- clock() deadline while waiting for a /sc status reply
    hello_sent   = false,
    zone_id      = nil,
    main_level   = nil,
    party_key    = '',
    player       = nil,
    recent       = {},        -- loop guard: text we injected ourselves
    dir          = nil,
    outbox       = nil,
    inbox        = nil,
    pending_in   = {},        -- decoded inbox lines waiting to be printed (rate limited)
    tracked      = {},        -- v2 guest NPCs: [entity index] = { name, sid, gone }
    last_guest   = 0,
    track_dirty  = true,
    sid_cache    = {},        -- v3: server id -> { name, t } (who is that actor?)
    tp_seen      = {},        -- v3: member name -> last TP we reported (for crossing 1000 up/down)
    last_tp      = 0,
    act_count    = 0,
    checks = {}, incoming = {},
    party_ids    = {},        -- v3: server ids of active party members
    last_party_action = -100, -- v3: clock() of the last action packet by/at a party member (combat signal)
    engaged_out  = false,     -- v3: we sent an 'engage' packet and have not sent 'disengage'
    fighting     = false,
    last_combat_sent = -100,
    last_combat_poll = 0,
};

-- Tunables
local POLL_INBOX_SEC = 0.25;
local FLUSH_OUT_SEC  = 0.20;
local STATE_POLL_SEC = 1.00;
local MAX_PRINT_PER_TICK = 3;
local MAX_OUT_BUF = 300;

-- Chat modes seen in text_in (low byte of e.mode).
-- Source: community-documented FFXI chat ids (Servo/Ashita v3 Chat.hpp, Windower chat modes).
-- {channel, is_outgoing}
local CHAT_MODES = {
    [1]  = { 'say',   true  },  [2]  = { 'say',   true  },
    [4]  = { 'tell',  true  },
    [5]  = { 'party', true  },
    [6]  = { 'ls',    true  },
    [9]  = { 'say',   false }, [10] = { 'say',   false },
    [12] = { 'tell',  false },
    [13] = { 'party', false },
    [14] = { 'ls',    false },
    -- v3.3 emotes (Ashita v3 Servo Chat.hpp: SentEmote 0x7 untargeted, SentEmoteTo 0xF targeted).
    [7]  = { 'emote', true  },
    [15] = { 'emote', true  },
};
-- Modes we inject with
local MODE_PARTY_IN = 13;
local MODE_SAY_IN   = 9;
local MODE_ECHO     = 206;

local JOBS = { 'WAR','MNK','WHM','BLM','RDM','THF','PLD','DRK','BST','BRD','RNG','SAM','NIN','DRG','SMN','BLU','COR','PUP','DNC','SCH','GEO','RUN' };

---------------------------------------------------------------------------
-- Helpers
---------------------------------------------------------------------------
-- Wall-clock seconds. os.clock() is CPU time (unreliable as a timer), so use GetTickCount via ffi when available.
local clock = os.clock;
do
    local ok, ffi = pcall(require, 'ffi');
    if ok then
        local ok2 = pcall(function ()
            ffi.cdef('uint32_t GetTickCount(void);');
            local _ = ffi.C.GetTickCount();
        end);
        if ok2 then
            clock = function () return tonumber(ffi.C.GetTickCount()) / 1000.0; end
        end
    end
    if rawget(_G, 'SQUADCHATTER_CLOCK') ~= nil then clock = _G.SQUADCHATTER_CLOCK; end   -- test hook
end

local function sys(msg)
    if ok_chat and chat ~= nil then
        print(chat.header(addon.name):append(chat.message(msg)));
    else
        print('[squadchatter] ' .. msg);
    end
end

-- Remove FFXI colour codes, auto-translate tokens and control bytes.
local function clean(s)
    if s == nil then return ''; end
    s = s:gsub('\30.', '');
    s = s:gsub('\31.', '');
    s = s:gsub('\239[\39\40]..', '');  -- auto-translate (0xEF 0x27/0x28 + 2 bytes)
    s = s:gsub('[%z\1-\31]', ' ');
    s = s:gsub('%s+', ' ');
    return (s:gsub('^%s+', ''):gsub('%s+$', ''));
end

-- Minimal JSON string escaper (bytes >= 127 become \u00XX so the file is always valid UTF-8).
local function jstr(s)
    s = tostring(s or '');
    s = s:gsub('[%c"\\\127-\255]', function (c)
        if c == '"' then return '\\"'; end
        if c == '\\' then return '\\\\'; end
        if c == '\n' then return '\\n'; end
        if c == '\r' then return '\\r'; end
        if c == '\t' then return '\\t'; end
        return string.format('\\u%04x', c:byte());
    end);
    return '"' .. s .. '"';
end

-- Encode a flat table of string/number/boolean/array-of-string values.
local function jencode(t, order)
    local parts = {};
    for _, k in ipairs(order) do
        local v = t[k];
        if v ~= nil then
            local enc;
            if type(v) == 'number' then enc = tostring(v);
            elseif type(v) == 'boolean' then enc = v and 'true' or 'false';
            elseif type(v) == 'table' then
                local items = {};
                for _, x in ipairs(v) do items[#items + 1] = jstr(x); end
                enc = '[' .. table.concat(items, ',') .. ']';
            else enc = jstr(v); end
            parts[#parts + 1] = jstr(k) .. ':' .. enc;
        end
    end
    return '{' .. table.concat(parts, ',') .. '}';
end

local ORDER = { 't', 'ch', 'who', 'self', 'target', 'text', 'actor', 'mob', 'item', 'level', 'id', 'name',
                'player', 'job', 'party', 'line', 'zone', 'name2', 'idx', 'dist', 'how', 'list', 'ts',
                'aid', 'hex', 'wsname', 'tp', 'state', 'ptype', 'radius', 'mobs', 'weapon', 'skill', 'kill_id',
                'landmarks', 'scan', 'diag' };

local function send(t)
    if #sc.out_buf >= MAX_OUT_BUF then table.remove(sc.out_buf, 1); end
    t.ts = os.time();
    sc.out_buf[#sc.out_buf + 1] = jencode(t, ORDER);
end

local function player_name()
    local ok, n = pcall(function () return AshitaCore:GetMemoryManager():GetParty():GetMemberName(0); end);
    if ok and n ~= nil and #n > 0 then sc.player = n; end
    return sc.player;
end

local function zone_name(id)
    local ok, n = pcall(function () return AshitaCore:GetResourceManager():GetString('zones.names', id); end);
    if ok and n ~= nil and #n > 0 then return n; end
    return nil;   -- the bridge has its own fallback table
end

local function party_list()
    local names = {};
    local ok = pcall(function ()
        local p = AshitaCore:GetMemoryManager():GetParty();
        for i = 0, 5 do
            if p:GetMemberIsActive(i) ~= 0 then
                local n = p:GetMemberName(i);
                if n ~= nil and #n > 0 then names[#names + 1] = n; end
            end
        end
    end);
    return names;
end

local function player_info()
    local job, lvl = '', 0;
    pcall(function ()
        local pl = AshitaCore:GetMemoryManager():GetPlayer();
        job = JOBS[pl:GetMainJob()] or '';
        lvl = pl:GetMainJobLevel();
        local sj = JOBS[pl:GetSubJob()];
        if sj ~= nil then job = job .. '/' .. sj; end
    end);
    return job, lvl;
end

-- Snapshot party vitals independently of TP and nearby scans. Zero MP can mean
-- a non-caster; report it only after seeing this member use an MP pool.
local function poll_vitals()
    local p = AshitaCore:GetMemoryManager():GetParty();
    local zid = sc.zone_id;
    if not sc.hello_sent or not zid or zid <= 0 or zid ~= p:GetMemberZone(0) then return; end
    if sc.vital_zone ~= zid then sc.vital_zone, sc.mp_users = zid, {}; end
    local rows, users = {}, {};
    for i = 0, 5 do
        pcall(function ()
            if p:GetMemberIsActive(i) == 0 or p:GetMemberZone(i) ~= zid then return; end
            local id, name = p:GetMemberServerId(i), p:GetMemberName(i);
            if not id or id <= 0 or not name or name == '' then return; end
            local hp = p:GetMemberHPPercent(i);
            if not hp or hp < 0 or hp > 100 then return; end
            local mp = -1;
            pcall(function ()
                local points, pct = p:GetMemberMP(i), p:GetMemberMPPercent(i);
                local key = tostring(id)..':'..tostring(p:GetMemberMainJob(i));
                if points and points > 0 then users[key] = true; end
                if pct and pct >= 0 and pct <= 100 and (users[key] or (points == 0 and sc.mp_users[key])) then
                    users[key], mp = true, pct;
                end
            end);
            rows[#rows+1] = string.format('%s|%d|%d', name, hp, mp);
        end);
    end
    sc.mp_users = users;
    send({t='vitals', zone=zid, list=rows});
end

local function party_info()
    -- names + main job/level of party slots 1..5 (squad mates when they are in the party). Best effort.
    local info = {};
    pcall(function ()
        local p = AshitaCore:GetMemoryManager():GetParty();
        for i = 1, 5 do
            if p:GetMemberIsActive(i) ~= 0 then
                local n = p:GetMemberName(i);
                if n ~= nil and #n > 0 then
                    local e = { name = n };
                    pcall(function () e.level = p:GetMemberMainJobLevel(i); end);
                    pcall(function () e.job = JOBS[p:GetMemberMainJob(i)]; end);
                    pcall(function () e.sjob = JOBS[p:GetMemberSubJob(i)]; end);
                    info[#info + 1] = e;
                end
            end
        end
    end);
    return info;
end

-- v4.2.6: read-only player facts from Ashita memory: race (for default pronouns) and the Boarding Permit key item (781).
local BOARDING_PERMIT_KI = 781;
local function player_race()
    local race = nil;
    pcall(function ()
        local idx = AshitaCore:GetMemoryManager():GetParty():GetMemberTargetIndex(0);
        race = AshitaCore:GetMemoryManager():GetEntity():GetRace(idx);
    end);
    if type(race) ~= 'number' or race < 1 or race > 8 then return nil; end
    return race;
end

local function has_boarding_permit()
    local v = nil;
    pcall(function () v = AshitaCore:GetMemoryManager():GetPlayer():HasKeyItem(BOARDING_PERMIT_KI); end);
    if v == nil then return nil; end
    return (v == true or v == 1);
end

-- Poll the Boarding Permit and tell the bridge when it changes (read-only; no database).
function poll_progress()
    local have = has_boarding_permit();
    if have ~= nil and have ~= sc.permit_last then
        sc.permit_last = have;
        send({ t = 'progress', boarding_permit = have });
    end
end

local function send_hello()
    local pname = player_name();
    if pname == nil then return false; end
    local job, lvl = player_info();
    local zid = nil;
    pcall(function () zid = AshitaCore:GetMemoryManager():GetParty():GetMemberZone(0); end);
    local permit = has_boarding_permit();
    sc.permit_last = permit;
    send({ t = 'hello', player = pname, job = job, level = lvl, id = zid, name = zid and zone_name(zid) or nil, party = party_list(), info = party_info(), race = player_race(), boarding_permit = permit });
    sc.hello_sent = true;
    return true;
end

---------------------------------------------------------------------------
-- Printing lines that came from the bridge
---------------------------------------------------------------------------
local function remember_injected(line)
    sc.recent[line] = clock();
end

local function inject(kind, speaker, text)
    if kind == 'hi' then sc.hello_sent = false; sc.track_dirty = true; return; end   -- bridge (re)started: introduce ourselves again
    if kind == 'track' then sc.track_dirty = true; return; end                        -- bridge changed the guest list
    if kind == 'add_target_guest' then
        local tname, tidx, tok = current_target_info();
        if tname == nil or #tname == 0 then
            sys('Target an NPC or bot in game first, then click Add target as guest.');
        elseif not tok then
            sys('Cannot add "' .. tname .. '" as a guest (target an NPC or player/bot, not a monster or yourself).');
        else
            send({ t = 'cmd', line = 'guest add ' .. tname, who = player_name(), target = tname, target_idx = tidx, target_guest_ok = true });
        end
        return;
    end
    local cm = AshitaCore:GetChatManager();
    if kind == 'party' then
        local line = '(' .. speaker .. ') ' .. text;
        remember_injected(line);
        cm:AddChatMessage(MODE_PARTY_IN, false, line);
    elseif kind == 'say' then
        local line = speaker .. ' : ' .. text;
        remember_injected(line);
        cm:AddChatMessage(MODE_SAY_IN, false, line);
    elseif kind == 'act_you' or kind == 'act_other' then
        local mode = tonumber(speaker);
        if not mode or mode < 1 or mode > 255 or mode % 1 ~= 0 then
            mode = 7;
        end
        remember_injected(text);
        cm:AddChatMessage(mode, false, text);
    elseif kind == 'emote' then
        -- v3.3 fake emote line, e.g. 'Kade waves back.' printed in emote colour (chat mode 7)
        remember_injected(text);
        cm:AddChatMessage(7, false, text);
    elseif kind:match('^ls%d*$') then
        -- linkshell chat line, fully formatted by the bridge (e.g. '<Tarry> hello').  Default chat mode 14 (LS, incoming).
        local mode = tonumber(kind:match('%d+')) or 14;
        remember_injected(text);
        cm:AddChatMessage(mode, false, text);
    elseif kind == 'narr' then
        local line = '~ ' .. text .. ' ~';
        remember_injected(line);
        cm:AddChatMessage(MODE_ECHO, false, line);
    else
        sys(text);   -- 'sys' and anything unknown
    end
end

local function poll_inbox()
    local f = io.open(sc.inbox, 'rb');
    if f == nil then return; end
    local size = f:seek('end');
    if size < sc.in_offset then sc.in_offset = 0; end        -- bridge truncated the file on start
    if size > sc.in_offset then
        f:seek('set', sc.in_offset);
        local data = f:read(size - sc.in_offset) or '';
        local last_nl = 0;
        for i = #data, 1, -1 do
            if data:byte(i) == 10 then last_nl = i; break; end
        end
        if last_nl > 0 then
            sc.in_offset = sc.in_offset + last_nl;
            for line in data:sub(1, last_nl):gmatch('([^\n]*)\n') do
                line = line:gsub('\r$', '');
                local kind, speaker, text = line:match('^([^\t]*)\t([^\t]*)\t(.*)$');
                if kind ~= nil and text ~= nil and #text > 0 then
                    sc.pending_in[#sc.pending_in + 1] = { kind, speaker, text };
                    sc.in_count = sc.in_count + 1;
                    sc.last_inbox_t = clock();
                    sc.status_wait = nil;
                end
            end
        end
    end
    f:close();
end

local function flush_out()
    if #sc.out_buf == 0 then return; end
    local f = io.open(sc.outbox, 'ab');
    if f == nil then return; end
    f:write(table.concat(sc.out_buf, '\n') .. '\n');
    f:close();
    sc.out_count = sc.out_count + #sc.out_buf;
    sc.out_buf = {};
end

-- v3.3: name of whatever the player currently has targeted (nil if nothing).
function current_target_info()
    local name, tidx, guest_ok = nil, nil, false;
    pcall(function ()
        local tg = AshitaCore:GetMemoryManager():GetTarget();
        local slot = 0;
        if tg:GetIsSubTargetActive() ~= 0 then slot = 1; end
        local idx = tg:GetTargetIndex(slot);
        if idx ~= nil and idx > 0 then
            local ent = GetEntity(idx);
            if ent ~= nil and ent.Name ~= nil and #tostring(ent.Name) > 0 then
                name = tostring(ent.Name);
                tidx = idx;
                local pname = sc.player or player_name();
                local flags = tonumber(ent.SpawnFlags) or 0;
                local is_mob = (bit.band(flags, 0x10) ~= 0);
                guest_ok = (not is_mob) and (pname == nil or name:lower() ~= pname:lower());
            end
        end
    end);
    return name, tidx, guest_ok;
end

function current_target_name()
    local name = current_target_info();
    return name;
end

---------------------------------------------------------------------------
-- Text capture (text_in). IMPORTANT: no printing from this handler (Ashita deadlock warning).
---------------------------------------------------------------------------
local function parse_chat(ch, outgoing, msg)
    local who, text;
    if ch == 'party' then
        who, text = msg:match('^%((.-)%) (.*)$');
    elseif ch == 'say' then
        who, text = msg:match('^(.-) : (.*)$');
    elseif ch == 'ls' then
        who, text = msg:match('^<(.-)> (.*)$');
    elseif ch == 'tell' then
        if outgoing then who, text = msg:match('^>>(.-) : (.*)$');
        else who, text = msg:match('^(.-)>> (.*)$'); end
    end
    return who, text;
end

local function handle_text(e)
    local msg = clean(e.message);
    -- v4.2.7: battle lines such as 'Kade defeats the Copper Quadav.' arrive with a trailing 0x7F + digit
    -- marker, which stopped the anchored 'defeats the' pattern from ever matching (no defeat events reached the bridge).
    msg = (msg:gsub('\127%d?%s*$', ''));
    if #msg == 0 or #msg > 400 then return; end

    -- loop guard: anything we injected ourselves (belt and braces on top of e.injected)
    local t = sc.recent[msg];
    if t ~= nil then
        if clock() - t < 30 then return; end
        sc.recent[msg] = nil;
    end

    local mid = bit.band(e.mode, 0xFF);

    if sc.debug and #msg > 0 then
        sc.dbg = sc.dbg or {};
        sc.dbg[#sc.dbg + 1] = string.format('[mode %d] %s', mid, msg:sub(1, 70));
        if #sc.dbg > 20 then table.remove(sc.dbg, 1); end
    end

    local pname = sc.player or player_name();

    -- v2: NPC dialogue lines.  Mode 150/151 = NPC chat (community-documented; /sc debug shows the real mode).
    -- The speaker name is on the line before " : " when the client prints one.
    if mid == 150 or mid == 151 then
        local who, text = msg:match('^(.-) : (.*)$');
        send({ t = 'npcsay', who = who or '', text = text or msg });
        return;
    end

    local info = CHAT_MODES[mid];

    -- v3.3: emote lines. Only the player's own emotes matter; the bridge parses actor/verb/target from the text.
    if info ~= nil and info[1] == 'emote' then
        local tname, tidx, tok = current_target_info();
        send({ t = 'emote', text = msg, mode = mid, targeted = (mid == 15), target = tname, target_idx = tidx, target_guest_ok = tok });
        return;
    end

    if info ~= nil then
        local ch, outgoing = info[1], info[2];
        local who, text = parse_chat(ch, outgoing, msg);
        local target, tidx, tok = nil, nil, nil;
        if ch == 'tell' and outgoing then target = who; who = pname; end
        if who == nil then who = outgoing and (pname or '?') or '?'; text = msg; end
        local is_self = outgoing or (pname ~= nil and who == pname);
        if ch == 'say' and is_self then
            target, tidx, tok = current_target_info();
        end
        send({ t = 'chat', ch = ch, who = who, self = is_self, target = target, target_idx = tidx, target_guest_ok = tok, text = text });
        return;
    end

    -- Not a chat line: look for notable system / battle lines.
    local actor, mob = msg:match('^(.-) defeats the (.-)%.$');
    local nm = nil;
    if actor == nil then actor, mob = msg:match('^(.-) defeats (.-)%.$'); nm = (actor ~= nil) and 'nm' or nil; end   -- no "the" = a named monster
    if actor ~= nil and #actor < 24 and not actor:find(' ') then
        -- Several victims with identical names may fall in one second.
        sc.defeat_seq = sc.defeat_seq + 1;
        local key = string.format('%d:%d:%s:%s', os.time(), sc.defeat_seq, actor, mob);
        send({ t = 'defeat', actor = actor, mob = mob, how = nm, kill_id = key });
        return;
    end
    local who, lvl = msg:match('^(.-) attains level (%d+)%.$');
    if who ~= nil and #who < 24 then
        send({ t = 'level', who = who, level = tonumber(lvl) });
        return;
    end
    who = msg:match('^(.-) falls to the ground%.$');
    if who ~= nil and #who < 24 and not who:find(' ') then
        send({ t = 'ko', who = who });
        return;
    end
    who, mob = msg:match('^(.-) obtains an? (.-)%.$');
    if who ~= nil and #who < 24 and not who:find(' ') then
        send({ t = 'item', who = who, item = mob });
        return;
    end
    local scn = msg:match('Skillchain: (%a+)');
    if scn ~= nil then
        send({ t = 'sc', name = scn });
        return;
    end
    -- v4.2.4: system lines about mission/quest/key item/rank/title progress (for post-cutscene banter).
    local low = msg:lower();
    if low:find('key item', 1, true) or low:find('mission', 1, true) or low:find('quest', 1, true)
       or low:match('rank %d') or low:find('rank increase', 1, true) or low:find('new title', 1, true)
       or low:find('title:', 1, true) then
        send({ t = 'sysline', text = msg });
    end
end

ashita.events.register('text_in', 'squadchatter_text_in', function (e)
    if (not sc.enabled) or e.injected or e.blocked then return; end
    local ok, err = pcall(handle_text, e);
    if not ok and sc.debug then sc.last_err = tostring(err); end
end);

---------------------------------------------------------------------------
-- v2: guest NPCs.  Talking to an NPC = outgoing packet 0x01A with Category 0 (community-documented).
---------------------------------------------------------------------------
local function entity_name(idx)
    local ok, n = pcall(function ()
        local e = GetEntity(idx);
        if e == nil then return nil; end
        return e.Name;
    end);
    if ok then return n; end
    return nil;
end

local function track_guest(idx, name)
    local sid = nil;
    pcall(function () sid = GetEntity(idx).ServerId; end);
    sc.tracked[idx] = { name = name, sid = sid, gone = 0 };
end

-- v4.3.2: the Mog Tent's work stations are furniture, not people.  Using one must not make it a guest or enter the story.
-- They are entities the server adds while the tent stands, so their index is 0x700 or higher; a real NPC keeps its name.
local TENT_STATIONS = { ['Hungry Hearth'] = true, ['Camp Desk'] = true, ['Cook'] = true, ['Brewer'] = true,
                        ['Geologist'] = true, ['Blacksmith'] = true, ['Tanner'] = true };

ashita.events.register('packet_out', 'squadchatter_packet_out', function (e)
    if (not sc.enabled) or e.injected then return; end
    if e.id == 0x01A then
        pcall(function ()
            local d = e.data;
            local cat = d:byte(0x0A + 1) + d:byte(0x0B + 1) * 256;
            if cat == 2 then sc.engaged_out = true; end          -- 0x01A category 2 = engage (community-documented)
            if cat == 4 then sc.engaged_out = false; end         -- category 4 = disengage
            if cat == 0 then
                local idx = d:byte(0x08 + 1) + d:byte(0x09 + 1) * 256;
                local name = entity_name(idx);
                if name ~= nil and #name > 0 and idx >= 0x400 and not (idx >= 0x700 and TENT_STATIONS[name]) then
                    track_guest(idx, name);
                    send({ t = 'npc', name = name, idx = idx, how = 'talk', id = sc.zone_id, party = party_list() });
                end
            end
        end);
    end
end);

---------------------------------------------------------------------------
-- v3: skillchain callouts.  Incoming packet 0x028 (battle2) is bit-packed: starting at byte 5 the stream is
--   actor(32) target_count(6) result_sum(4) category(4) param(32) recast(32) ...
-- (Ashita 'actionparse' + LandSandBoat 0x028_battle2).  Category 3 = weapon skill finish; param low 16 bits = WS id.
-- We only decode the header here; the full packet goes to the bridge as hex and Python decodes the skillchain
-- add-effect.  Nothing is printed from here.
---------------------------------------------------------------------------
local function rbits(d, pos, n)
    local v, mul, rem = 0, 1, n;
    while rem > 0 do
        local byte = d:byte(math.floor(pos / 8) + 1) or 0;
        local off = pos % 8;
        local take = math.min(8 - off, rem);
        v = v + (math.floor(byte / (2 ^ off)) % (2 ^ take)) * mul;
        mul = mul * (2 ^ take);
        pos = pos + take;
        rem = rem - take;
    end
    return v;
end

local function actor_name(aid, now)
    local c = sc.sid_cache[aid];
    if c ~= nil and (c.name ~= nil or now - c.t < 10) then return c.name; end
    local name = nil;
    pcall(function ()
        local p = AshitaCore:GetMemoryManager():GetParty();
        for i = 0, 5 do
            if p:GetMemberIsActive(i) ~= 0 and p:GetMemberServerId(i) == aid then name = p:GetMemberName(i); return; end
        end
    end);
    if name == nil then
        for idx = 0, 0x8FF do                                   -- squad mates / pets / trusts are plain entities
            local ok, ent = pcall(GetEntity, idx);
            if ok and ent ~= nil and ent.ServerId == aid and ent.Name ~= nil and #tostring(ent.Name) > 0 then
                name = tostring(ent.Name); break;
            end
        end
    end
    sc.sid_cache[aid] = { name = name, t = now };
    return name;
end

local handle_qlog, handle_weather;
local function tohex(d)
    local t = {};
    for i = 1, #d do t[i] = string.format('%02x', d:byte(i)); end
    return table.concat(t);
end

-- Passive only. Never issue /check or replace the game's own messages.
local function handle_check(d)
    if not d or #d < 26 then return; end
    local msg = rbits(d, 192, 15);
    local sid = rbits(d, 64, 32);
    if msg == 6 or msg == 20 then
        sc.checks[sid], sc.incoming[sid] = nil, nil;
        return;
    end
    if msg ~= 249 and (msg < 170 or msg > 178) then return; end
    local p = AshitaCore:GetMemoryManager():GetParty();
    if rbits(d, 32, 32) ~= p:GetMemberServerId(0) or sc.zone_id ~= p:GetMemberZone(0) then return; end
    local con = msg == 249 and 8 or rbits(d, 128, 32) - 64;
    if con >= 0 and (con <= 7 or msg == 249) then
        local job, level = player_info();
        sc.checks[sid] = { con = con, at = clock(), job = job, level = level };
    end
end

-- Same variable-width target/result layout as sc_engine.decode_action. Party
-- members hit by an area attack need not be the first target in the packet.
local function attacks_party(d, cmd)
    if cmd ~= 1 and cmd ~= 2 and cmd ~= 4 and cmd ~= 11 then return false; end
    local pos, limit = 150, #d * 8;
    for i = 1, rbits(d, 72, 6) do
        if pos + 36 > limit then return false; end
        local ours = sc.party_ids[rbits(d, pos, 32)];
        local count = rbits(d, pos + 32, 4);
        pos = pos + 36;
        for j = 1, count do
            if pos + 87 > limit then return false; end
            local msg = rbits(d, pos + 44, 10);
            -- Spells can also be friendly. Require a damage message.
            if ours and (cmd ~= 4 or msg == 2 or msg == 252 or msg == 265 or msg == 648) then return true; end
            pos = pos + 85;
            pos = pos + 1 + rbits(d, pos, 1) * 37;
            pos = pos + 1 + rbits(d, pos, 1) * 34;
        end
    end
    return false;
end

local function handle_action(e)
    local d = e.data;
    if d == nil or #d < 15 or #d > 400 then return; end
    local cmd = rbits(d, 82, 4);
    local aid = rbits(d, 40, 32);
    -- combat signal for the linkshell: an action by a party member, or a monster action aimed at one (first target id @ bit 150)
    if cmd ~= 0 and #d >= 23 then
        -- Only a hostile action by this actor against our party, never TP, claim or proximity.
        if not sc.party_ids[aid] and attacks_party(d, cmd) then
            sc.incoming[aid] = clock();
            sc.last_party_action = sc.incoming[aid];
        end
        if sc.party_ids[aid] or (cmd ~= 5 and sc.party_ids[rbits(d, 150, 32)]) then sc.last_party_action = clock(); end
    end
    if cmd ~= 3 then return; end                                -- 3 = weapon skill finish
    local name = actor_name(aid, clock());
    if name == nil then return; end
    local wsid = rbits(d, 86, 16);
    local wsname = nil;
    pcall(function () wsname = AshitaCore:GetResourceManager():GetString('weaponskills.names', wsid); end);
    if wsname ~= nil and #wsname == 0 then wsname = nil; end
    sc.act_count = sc.act_count + 1;
    send({ t = 'act', aid = aid, actor = name, id = wsid, wsname = wsname, hex = tohex(d) });
end

-- v3.4: quest/mission log (0x056) and weather/Vana'diel time (0x057), read client-side from packets the server already sends (no database).
-- The bridge decodes them; we only forward the raw bytes, and only when they changed.
sc.qlog_last = sc.qlog_last or {};
function handle_qlog(e)
    local d = e.data;
    if d == nil or #d < 0x28 then return; end
    local ptype = d:byte(0x25) + d:byte(0x26) * 256;
    local hx = tohex(d:sub(5, 36));
    if sc.qlog_last[ptype] == hx then return; end
    sc.qlog_last[ptype] = hx;
    send({ t = 'qlog', ptype = ptype, hex = hx });
end

function handle_weather(e)
    local d = e.data;
    if d == nil or #d < 9 then return; end
    local vt = d:byte(5) + d:byte(6) * 256 + d:byte(7) * 65536 + d:byte(8) * 16777216;
    local wid = d:byte(9);
    local bucket = math.floor(vt / 60);                         -- re-send at most about once per Vana'diel hour
    if sc.weather_last == wid .. ':' .. bucket then return; end
    sc.weather_last = wid .. ':' .. bucket;
    send({ t = 'weather', id = wid, tp = vt });
end

ashita.events.register('packet_in', 'squadchatter_packet_in', function (e)
    if (not sc.enabled) or e.injected then return; end
    if e.id == 0x0028 then pcall(handle_action, e);
    elseif e.id == 0x0029 then pcall(handle_check, e.data);
    elseif e.id == 0x0056 then pcall(handle_qlog, e);
    elseif e.id == 0x0057 then pcall(handle_weather, e);
    elseif e.id == 0x0032 then
        -- v4.2.4 fallback only if the entity status could not be read
        if sc.status_readable == nil and not sc.in_cutscene then sc.in_cutscene = true; send({ t = 'cutscene', state = 'start', how = 'packet' }); end
    end
end);

-- v4.2.4: cutscene start/end. Player entity status 4 = in an event/cutscene (same GetStatus used for combat).
-- Also watch incoming event packets 0x032 (event start), 0x033 (event/menu string), 0x034 (event update) as a fallback.
function poll_cutscene()
    local st = nil;
    pcall(function ()
        local idx = AshitaCore:GetMemoryManager():GetParty():GetMemberTargetIndex(0);
        st = AshitaCore:GetMemoryManager():GetEntity():GetStatus(idx);
    end);
    if st == nil then return; end
    local inside = (st == 4);
    if sc.status_readable == nil then sc.status_readable = true; end
    if inside ~= (sc.in_cutscene or false) then
        sc.in_cutscene = inside;
        send({ t = 'cutscene', state = inside and 'start' or 'end', how = 'status' });
    end
end

-- TP: report only when a party member crosses 1000 (up or down).  GetMemberTP is the party manager's TP reader.
local function poll_tp()
    local p = AshitaCore:GetMemoryManager():GetParty();
    local ids, any_tp = {}, false;
    for i = 0, 5 do
        if p:GetMemberIsActive(i) ~= 0 then
            local n = p:GetMemberName(i);
            local tp = p:GetMemberTP(i);
            local sid = p:GetMemberServerId(i);
            if sid ~= nil and sid ~= 0 then ids[sid] = true; end
            if tp ~= nil and tp > 0 then any_tp = true; end
            if n ~= nil and #n > 0 and tp ~= nil then
                local prev = sc.tp_seen[n];
                local was, is = (prev ~= nil and prev >= 1000), (tp >= 1000);
                if prev == nil and is or (prev ~= nil and was ~= is) then
                    send({ t = 'tp', who = n, tp = tp });
                end
                sc.tp_seen[n] = tp;
            end
        end
    end
    sc.party_ids = ids;
    sc.any_tp = any_tp;
end

-- v3 combat state for the linkshell's hard "never chatter in battle" rule.  Signals (any one = fighting):
--   entity status 'engaged' (best effort - API name unverified, so wrapped), an engage packet we sent, any party member
--   holding TP (TP only builds in combat), or a recent action packet by/at a party member.
local function entity_engaged()
    local st = nil;
    pcall(function ()
        local idx = AshitaCore:GetMemoryManager():GetParty():GetMemberTargetIndex(0);
        st = AshitaCore:GetMemoryManager():GetEntity():GetStatus(idx);
    end);
    if st == nil then return nil; end
    return st == 1;
end

local function poll_combat(now)
    local eng = entity_engaged();
    if eng ~= nil then sc.engaged_out = eng; end                 -- trust the game's own status when we can read it
    local fighting = sc.engaged_out or sc.any_tp or (now - sc.last_party_action < 6);
    if fighting ~= sc.fighting or (fighting and now - sc.last_combat_sent >= 5) then
        sc.fighting = fighting;
        sc.last_combat_sent = now;
        send({ t = 'combat', state = fighting and 'engaged' or 'idle' });
    end
end

-- Ask the bridge which guests it wants tracked (covers guests added by name or by /sc guest add).
local function read_track_file()
    local f = io.open(sc.dir .. 'track.txt', 'rb');
    if f == nil then return; end
    local want = {};
    for line in f:lines() do
        local n = line:gsub('[\r\n]', ''):gsub('^%s+', ''):gsub('%s+$', '');
        if #n > 0 then want[n:lower()] = true; end
    end
    f:close();
    -- drop tracked entities the bridge no longer wants
    for idx, g in pairs(sc.tracked) do
        if not want[g.name:lower()] then sc.tracked[idx] = nil; end
    end
    -- find the rest nearby by scanning the entity list (NPCs/objects live at indices 0x400..0x8FF)
    local missing = {};
    for n in pairs(want) do
        local found = false;
        for _, g in pairs(sc.tracked) do if g.name:lower() == n then found = true; end end
        if not found then missing[n] = true; end
    end
    if next(missing) ~= nil then
        for idx = 0x400, 0x8FF do
            local ok, ent = pcall(GetEntity, idx);
            if ok and ent ~= nil and ent.Name ~= nil and missing[tostring(ent.Name):lower()] then
                track_guest(idx, ent.Name);
            end
        end
    end
end

local function poll_guests()
    if sc.track_dirty then
        sc.track_dirty = false;
        pcall(read_track_file);
    end
    local list = {};
    for idx, g in pairs(sc.tracked) do
        local ok, ent = pcall(GetEntity, idx);
        local alive = ok and ent ~= nil and ent.Name ~= nil and tostring(ent.Name):lower() == g.name:lower()
                      and (g.sid == nil or ent.ServerId == g.sid);
        if alive then
            g.gone = 0;
            local d = -1;
            pcall(function () d = math.sqrt(ent.Distance); end);   -- Distance is stored squared
            list[#list + 1] = string.format('%s|%.1f', g.name, d);
        else
            g.gone = g.gone + 1;
            if g.gone >= 3 then
                list[#list + 1] = g.name .. '|-1';
                sc.tracked[idx] = nil;
            end
        end
    end
    if #list > 0 then send({ t = 'guestdist', list = list }); end
end

---------------------------------------------------------------------------
-- Per-frame work: flush outbox, poll inbox, print queued lines, poll game state
---------------------------------------------------------------------------
---------------------------------------------------------------------------
-- v4.2.7: nearby mob awareness + player main-hand weapon (read-only memory)
---------------------------------------------------------------------------
local function read_nearby_cfg()
    local radius, enabled = 35, true;
    pcall(function ()
        local base = tostring(addon.path or ''):gsub('[\\/]+$', '');
        local f = io.open(base .. '/config.json', 'rb');
        if f == nil then return; end
        local txt = f:read('*a') or '';
        f:close();
        local r = txt:match('"nearby_mobs_radius"%s*:%s*(%d+)');
        if r ~= nil then radius = tonumber(r) or 35; end
        if txt:match('"nearby_mobs_enabled"%s*:%s*false') then enabled = false; end
    end);
    if radius < 10 then radius = 10; end
    if radius > 40 then radius = 40; end
    return radius, enabled;
end

local function party_name_set()
    local set = {};
    pcall(function ()
        local p = AshitaCore:GetMemoryManager():GetParty();
        for i = 0, 17 do
            if p:GetMemberIsActive(i) ~= 0 then
                local n = p:GetMemberName(i);
                if n ~= nil and #tostring(n) > 0 then set[tostring(n):lower()] = true; end
            end
        end
    end);
    for _, n in ipairs(party_list() or {}) do set[tostring(n):lower()] = true; end
    local pn = sc.player or player_name();
    if pn ~= nil then set[tostring(pn):lower()] = true; end
    return set;
end

-- Named world objects only. Do not forward names of arbitrary NPCs or players.
local places = {
    ['the afflictor']=true, ['the mute']=true, ['heavy sliding door']=true, ['jail door']=true,
    ['survival guide']=true, ['stone monument']=true, ['cermet headstone']=true,
    ['cavernous maw']=true, ['telepoint']=true, ['shattered telepoint']=true,
    ['signpost']=true, ['outpost']=true, ['planar rift']=true, ['proto-waypoint']=true,
    ['waypoint']=true, ['dimensional portal']=true, ['runic portal']=true,
    ['burning circle']=true, ['entry gate']=true, ['ancient apparatus']=true,
    ['strange apparatus']=true, ['gate of the gods']=true, ['heavy iron gate']=true,
    ['goblin footprint']=true, ['cargo ship door']=true, ['somnial threshold']=true,
    ['mining point']=true, ['excavation point']=true, ['logging point']=true,
    ['harvesting point']=true, ['armoury crate']=true, ['transcendental radiance']=true,
    ['protocrystal']=true, ['runic seal']=true, ['runic lamp']=true, ['iron gate']=true,
    ['memory flux']=true, ['rendezvous point']=true, ['legion portal']=true,
    ['rune of release']=true, ['ancient lockbox']=true, ['lacuna whorl']=true,
    ['dawn aureola']=true, ['twilight aureola']=true, ['hut door']=true,
    ['treasure coffer']=true, ['hollowed pathway']=true, ['waterways overlook']=true,
    ['antiquated sluice gate']=true, ['sluice gate']=true, ['entrance: coliseum']=true,
    ['banishing gate']=true, ['crystal line']=true, ['elevator']=true,
};
local function landmark(name, sid)
    if sid == 17748035 or sid == 17748038 then return 'Metalworks lift'; end
    local n = name:lower();
    if places[n] or n:match('^home point%s*#?%d*$') or n:match('^door:%s*%S')
       or n:match('^gate:%s*%S') or n:match('^crag of ') or n:match(' protocrystal$')
       or n:match('^apollyon coffer #%d+$') or n:match('^temenos coffer #%d+$') then return name; end
end

local function position(em, i)
    if not i or i <= 0 then return; end
    local x, y, z = em:GetLocalPositionX(i), em:GetLocalPositionY(i), em:GetLocalPositionZ(i);
    if x and y and z then return {x,y,z}; end
end

-- Use the entity manager directly. A missing optional field must not discard the whole entity.
local function scan_nearby_mobs(radius, now)
    local mm = AshitaCore:GetMemoryManager();
    local em, p = mm:GetEntity(), mm:GetParty();
    local zid = p:GetMemberZone(0);
    if not em or not zid or zid == 0 or zid ~= sc.zone_id then return {}, {}, 'unavailable', 'zone or entity manager'; end
    local me = p:GetMemberTargetIndex(0);
    if not me or me <= 0 or (p:GetMemberServerId(0) or 0) <= 0 or em:GetServerId(me) ~= p:GetMemberServerId(0) then
        return {}, {}, 'unavailable', 'player loading';
    end
    local _, origin = pcall(position, em, me);
    if type(origin) ~= 'table' then origin = nil; end
    local job, level = player_info();
    local party, pets = party_name_set(), {};
    local rows, marks, seen = {}, {}, {};
    local loaded, candidates, dead, outside, errors, old_filter = 0, 0, 0, 0, 0, 0;
    local hidden, excluded, fallback, checked = 0, 0, 0, 0;
    local target, target_diag;
    pcall(function ()
        local tg = mm:GetTarget();
        target = tg:GetTargetIndex(tg:GetIsSubTargetActive() ~= 0 and 1 or 0);
    end);
    local function inspect(i)
        local sid = em:GetServerId(i);
        if not sid or sid <= 0 then return; end
        local flags = em:GetSpawnFlags(i);
        if not flags then errors = errors + 1; return; end
        if bit.band(flags, 1) ~= 0 then
            local ok, pet = pcall(em.GetPetTargetIndex, em, i);
            if ok and pet and pet > 0 then pets[pet] = true; end
            return;
        end
        if math.floor(sid / 4096) ~= 4096 + zid or sc.party_ids[sid] then return; end
        loaded = loaded + 1;
        local mob = bit.band(flags, 0x10) ~= 0;
        if mob then candidates = candidates + 1; end
        local ok, render = pcall(em.GetRenderFlags0, em, i);
        if i == target then
            target_diag = string.format(' target flags=0x%X render=%s', flags, tostring(ok and render or '?'));
        end
        if ok and render == 0 then hidden = hidden + 1; return; end
        if mob then
            local hp, status = em:GetHPPercent(i), em:GetStatus(i);
            if i == target then target_diag = target_diag .. ' hp=' .. tostring(hp); end
            if not hp then errors = errors + 1; return; end
            if hp <= 0 or status == 2 or status == 3 then dead = dead + 1; return; end
            if bit.band(flags, 0x20) ~= 0 or (ok and render and bit.band(render, 0x200) ~= 0) then
                old_filter = old_filter + 1;
            end
        end
        local dist;
        if origin then
            local valid, pos = pcall(position, em, i);
            if valid and pos then
                dist = math.sqrt((pos[1]-origin[1])^2 + (pos[2]-origin[2])^2 + (pos[3]-origin[3])^2);
            end
        end
        if not dist then
            fallback = fallback + 1;
            local d2 = em:GetDistance(i);
            if d2 and d2 >= 0 then dist = math.sqrt(d2); end
        end
        if not dist or dist ~= dist then errors = errors + 1; return; end
        if i == target then target_diag = target_diag .. string.format(' %.1fy', dist); end
        if dist > radius then
            if mob then outside = outside + 1; end
            return;
        end
        local name = tostring(em:GetName(i) or ''):gsub('[|%c]', ' '):gsub('%s+$', '');
        if party[name:lower()] then excluded = excluded + 1; return; end
        if not mob then
            local place = landmark(name, sid);
            if place then marks[#marks+1] = { name=place, sid=sid, dist=dist }; end
            return;
        end
        if name == '' then errors = errors + 1; return; end
        local check = sc.checks[sid];
        if check and (now-check.at > 120 or job ~= check.job or level ~= check.level) then
            sc.checks[sid], check = nil, nil;
        end
        if check then checked = checked + 1; end
        local hit = sc.incoming[sid] and now-sc.incoming[sid] <= 6;
        seen[sid] = true;
        rows[#rows+1] = { name=name, sid=sid, idx=i, dist=dist, con=check and check.con or -1, hit=hit and 1 or 0 };
    end
    for i = 1, 0x8FF do
        if not pcall(inspect, i) then errors = errors + 1; end
    end
    for sid in pairs(sc.checks) do if not seen[sid] then sc.checks[sid] = nil; end end
    for sid, at in pairs(sc.incoming) do if not seen[sid] or now-at > 6 then sc.incoming[sid] = nil; end end
    local function closer(a,b)
        if a.dist == b.dist then return a.sid < b.sid; end
        return a.dist < b.dist;
    end
    table.sort(rows, closer);
    table.sort(marks, closer);
    local mobs, landmarks = {}, {};
    for _, row in ipairs(rows) do
        if pets[row.idx] then excluded = excluded + 1;
        else
            mobs[#mobs+1] = string.format('%s|1|%.1f|%d|%d|%d', row.name, row.dist, row.sid, row.con, row.hit);
        end
    end
    for i = 1, math.min(#marks, 3) do
        local m = marks[i];
        landmarks[i] = string.format('%s|%.1f|%d', m.name, m.dist, m.sid);
    end
    local diag = string.format('loaded=%d monsters=%d dead=%d outside=%d oldMask=%d errors=%d',
        loaded, candidates, dead, outside, old_filter, errors);
    diag = diag .. string.format(' hidden=%d excluded=%d d2=%d checked=%d', hidden, excluded, fallback, checked)
           .. (target_diag or '');
    local state = (errors > 0 or loaded == 0) and 'partial' or 'ok';
    return mobs, landmarks, state, diag;
end

local function poll_nearby(now)
    if (now - (sc.nearby_cfg_t or -100)) >= 30 then
        sc.nearby_cfg_t = now;
        sc.nearby_radius, sc.nearby_enabled = read_nearby_cfg();
    end
    if sc.nearby_enabled == false or not sc.hello_sent or not sc.enabled then return; end
    local radius = sc.nearby_radius or 35;
    local ok, list, marks, state, diag = pcall(scan_nearby_mobs, radius, now);
    if not ok then list, marks, state, diag = {}, {}, 'unavailable', 'entity read failed'; end
    local combat = (sc.engaged_out or now-sc.last_party_action < 6) and 'battle' or 'idle';
    local key = state .. combat .. table.concat(list, ';') .. '/' .. table.concat(marks, ';');
    if key ~= sc.nearby_key or (now - (sc.nearby_sent_t or 0)) >= 5.0 then
        sc.nearby_key, sc.nearby_sent_t = key, now;
        send({ t='nearby_mobs', zone=sc.zone_id, radius=radius, level=sc.main_level,
               state=combat, mobs=list, landmarks=marks, scan=state, diag=diag });
    end
end

-- FFXI item Skill ids -> weapon skill category names used by the skillchain engine.
local SKILL_WEAPON = {
    [1] = 'hand_to_hand', [2] = 'dagger', [3] = 'sword', [4] = 'great_sword', [5] = 'axe', [6] = 'great_axe',
    [7] = 'scythe', [8] = 'polearm', [9] = 'katana', [10] = 'great_katana', [11] = 'club', [12] = 'staff',
    [25] = 'archery', [26] = 'marksmanship',
};

local function poll_player_weapon()
    if not sc.hello_sent then return; end
    local skill, item_id = nil, nil;
    pcall(function ()
        local mm = AshitaCore:GetMemoryManager();
        local eq = mm:GetInventory():GetEquippedItem(0);        -- slot 0 = main hand
        if eq == nil then return; end
        local idx = bit.band(tonumber(eq.Index) or 0, 0xFF);
        local cont = bit.band(tonumber(eq.Slot) or 0, 0xFF);    -- container the item lives in (low byte)
        if idx == 0 then skill = 0; return; end                 -- bare hands
        local item = mm:GetInventory():GetContainerItem(cont, idx);
        if item == nil then return; end
        item_id = tonumber(item.Id);
        if item_id == nil or item_id == 0 or item_id == 65535 then return; end
        local res = AshitaCore:GetResourceManager():GetItemById(item_id);
        if res ~= nil then skill = tonumber(res.Skill); end
    end);
    if skill == nil then return; end
    local w = SKILL_WEAPON[skill] or (skill == 0 and 'hand_to_hand' or nil);
    if w ~= nil and (w ~= sc.player_weapon or item_id ~= sc.player_weapon_item) then
        sc.player_weapon, sc.player_weapon_item = w, item_id;
        send({ t = 'player_weapon', weapon = w, skill = skill });
    end
end

local function poll_state(now)
    -- zone
    local zid = nil;
    pcall(function () zid = AshitaCore:GetMemoryManager():GetParty():GetMemberZone(0); end);
    if zid ~= nil and zid ~= 0 and zid ~= sc.zone_id then
        local first = (sc.zone_id == nil);
        sc.zone_id = zid;
        sc.checks, sc.incoming, sc.nearby_key = {}, {}, nil;
        sc.tracked = {};
        sc.track_dirty = true;
        if not first then
            send({ t = 'zone', id = zid, name = zone_name(zid), party = party_list() });
        end
    end
    -- level
    local job, lvl = player_info();
    if lvl ~= nil and lvl > 0 then
        if sc.main_level ~= nil and lvl > sc.main_level then
            send({ t = 'level', who = player_name() or '?', level = lvl, job = job });
        end
        sc.main_level = lvl;
    end
    -- party roster
    local names = party_list();
    local key = table.concat(names, ',');
    if key ~= sc.party_key then
        sc.party_key = key;
        if sc.hello_sent then send({ t = 'party', party = names, info = party_info() }); end
    end
    if not sc.hello_sent then send_hello(); end
end

ashita.events.register('d3d_present', 'squadchatter_present', function ()
    if sc.inbox == nil then return; end
    local now = clock();

    if now - sc.last_flush >= FLUSH_OUT_SEC then
        sc.last_flush = now;
        flush_out();
    end

    if now - sc.last_in_poll >= POLL_INBOX_SEC then
        sc.last_in_poll = now;
        pcall(poll_inbox);
    end

    -- print a few queued lines per tick so a burst does not flood the screen
    local n = 0;
    while n < MAX_PRINT_PER_TICK and #sc.pending_in > 0 do
        local item = table.remove(sc.pending_in, 1);
        if sc.in_cutscene and item[1] ~= 'sys' and item[1] ~= 'add_target_guest' and item[1] ~= 'track' and item[1] ~= 'hi' then
            -- v4.2.4: drop squad/guest/linkshell/narration lines that arrive during a cutscene
        else
            pcall(inject, item[1], item[2], item[3]);
        end
        n = n + 1;
    end

    if now - (sc.last_vitals or -3) >= 3 then
        sc.last_vitals = now;
        pcall(poll_vitals);
    end
    if now - sc.last_tp >= 0.5 then
        sc.last_tp = now;
        pcall(poll_tp);
    end
    if now - sc.last_combat_poll >= 1.0 then
        sc.last_combat_poll = now;
        pcall(poll_combat, now);
    end
    if now - (sc.last_cutscene_poll or 0) >= 0.25 then
        sc.last_cutscene_poll = now;
        pcall(poll_cutscene);
    end
    if now - (sc.last_progress_poll or 0) >= 3.0 then
        sc.last_progress_poll = now;
        pcall(poll_progress);
    end

    if now - sc.last_guest >= 1.0 then
        sc.last_guest = now;
        pcall(poll_guests);
    end
    if now - (sc.last_nearby or 0) >= 2.0 then
        sc.last_nearby = now;
        pcall(poll_nearby, now);
    end
    if now - (sc.last_weapon_poll or 0) >= 3.0 then
        sc.last_weapon_poll = now;
        pcall(poll_player_weapon);
    end

    if now - sc.last_state >= STATE_POLL_SEC then
        sc.last_state = now;
        pcall(poll_state, now);
        -- expire loop-guard entries
        for k, t in pairs(sc.recent) do
            if now - t > 60 then sc.recent[k] = nil; end
        end
        if sc.status_wait ~= nil and now > sc.status_wait then
            sc.status_wait = nil;
            sys('No answer from the bridge. Is start_bridge.bat running? (' .. sc.dir .. ')');
        end
    end
end);

---------------------------------------------------------------------------
-- Commands:  /sc ...   (alias /squadchatter)
---------------------------------------------------------------------------
local HELP = {
    '/sc narration on|off | window party|log   toggle *action* narration & chat window',
    '/sc nearby                current sightings, landmarks and scan diagnostics',
    '/sc colors                preview action chat colours',
    '/sc say <text>            speak to the whole squad',
    '/sc who                   who is in the squad + talkativeness',
    '/sc recap [update]        show the story so far (update = write a fresh summary)',
    '/sc note <text>           add a canon story note',
    '/sc mode ai|script|mixed  how the tale keeper works',
    '/sc play [scene]          play a scripted scene (no name = list)',
    '/sc talk <name> <0-100|silent|quiet|normal|chatty>',
    '/sc mood <name> <silent|quiet|normal|chatty>',
    '/sc interest <name> <topic> <0-1> [kw1,kw2]',
    '/sc chance <0-100>        ambient chatter rate',
    '/sc tallies               show counts  |  /sc untrack <label>   stop one tally by its full name',
    '/sc ls <text>             talk in your linkshell  |  /sc ls recruit [name] [archetype] [style]  list kick set talk',
    '/sc sc off|minimal|normal|full | weapon <name> <type> | mute <name> | test',
    '/sc emotes on|off|test    squad & guests react to your emotes (/wave, /bow, /em ...)',
    '/sc guests | /sc guest add [name] | /sc guest drop <name>   NPC/bot guests (no name = target)',
    '/sc story  |  /sc story add <text>   show the story focus  |  add a line to your own story (canon)',
    '/sc camp  |  /sc camp on|off   what the squad knows about your Mog Tent  |  camp talk on or off',
    '/sc pronouns he|she|they|auto   pronouns the squad uses for your character (auto = from race)',
    '/sc enable|disable <name> /sc status /sc reload /sc on|off /sc debug',
};

ashita.events.register('command', 'squadchatter_command', function (e)
    local first = e.command:match('^(%S+)');
    if first == nil then return; end
    first = first:lower();
    if first ~= '/sc' and first ~= '/squadchatter' then return; end
    e.blocked = true;

    local rest = e.command:match('^%S+%s*(.*)$') or '';
    local verb = (rest:match('^(%S+)') or ''):lower();

    if verb == '' or verb == 'help' then
        sys('SquadChatter ' .. addon.version .. ' - commands:');
        for _, l in ipairs(HELP) do sys(l); end
        return;
    end

    if verb == 'colors' then
        sys('Pick narration.you_mode (purple) and narration.other_mode (gold) in config.json. Use /sc reload.');
        for _, mode in ipairs({7, 15, 121, 123, 127, 158, 180, 200, 206}) do
            inject('act_other', tostring(mode), 'Chat mode ' .. mode .. '   A traveller waves.');
        end
        return;
    end
    if verb == 'on' or verb == 'off' then
        sc.enabled = (verb == 'on');
        sc.checks, sc.incoming, sc.nearby_key = {}, {}, nil;
        sys('Capturing chat/events: ' .. (sc.enabled and 'ON' or 'OFF'));
        send({ t = 'cmd', line = verb });
        return;
    end

    if verb == 'debug' then
        sc.debug = not sc.debug;
        sys('Debug ' .. (sc.debug and 'ON (use /sc debug again to print the last 20 captured lines + modes)' or 'OFF'));
        if not sc.debug and sc.dbg then
            for _, l in ipairs(sc.dbg) do sys(l); end
            sc.dbg = nil;
        end
        return;
    end

    if verb == 'nearby' or verb == 'mobs' then
        sc.nearby_key = nil;
        pcall(poll_nearby, clock());
    end
    if verb == 'status' then
        sys(string.format('addon: %s | sent %d | received %d | folder %s',
            sc.enabled and 'on' or 'OFF', sc.out_count, sc.in_count, sc.dir or '?'));
        sc.status_wait = clock() + 4;
    elseif verb == 'say' then
        local text = rest:match('^%S+%s+(.*)$');
        if text == nil or #text == 0 then sys('Usage: /sc say <text>'); return; end
        sys('You (to the squad): ' .. text);
    end

    -- Everything else is handled by the Python bridge.
    local tname, tidx, tok = nil, nil, nil;
    if verb == 'ls' or verb == 'guest' then    -- /sc ls recruit or /sc guest add with no name uses your current target
        tname, tidx, tok = current_target_info();
    end
    send({ t = 'cmd', line = rest, who = player_name(), target = tname, target_idx = tidx, target_guest_ok = tok });
end);

---------------------------------------------------------------------------
-- load / unload
---------------------------------------------------------------------------
-- PLAY loads enabled addons. Never launch from a frame, zone or incoming chat event.
local function start_on_play(base)
    if base == '' or not ashita.misc or not ashita.misc.execute then return end
    local ffi = require('ffi')
    if ffi.os ~= 'Windows' then return end
    pcall(ffi.cdef, 'const char *wine_get_version(void);')
    if pcall(function () return ffi.load('ntdll').wine_get_version end) then return end
    local prefs = io.open(base .. '/app_settings.json', 'rb')
    if prefs then
        local settings = prefs:read('*a')
        prefs:close()
        if settings:match('"start_on_play"%s*:%s*false') then return end
    end
    local exe = base .. '\\SquadChatter.exe'
    if ashita.fs.exists(exe) then ashita.misc.execute(exe, '--play', 7) end
end

ashita.events.register('load', 'squadchatter_load', function ()
    local base = tostring(addon.path or ''):gsub('[\\/]+$', '');
    sc.dir    = base .. '/bridge/';
    sc.outbox = sc.dir .. 'outbox.jsonl';
    sc.inbox  = sc.dir .. 'inbox.txt';
    if not ashita.fs.exists(sc.dir) then ashita.fs.create_dir(sc.dir); end

    -- start reading the inbox from its current end (skip stale lines)
    local f = io.open(sc.inbox, 'rb');
    if f ~= nil then sc.in_offset = f:seek('end') or 0; f:close(); end

    sc.hello_sent = false;
    if not pcall(start_on_play, base) then sys('Could not open Squad Chatter. Use Open on the Mods page.'); end
    sys('Squad Chatter 4.0 extras loaded. When Forever squad chat is on, talk in party chat (Forever answers). /sc help');
end);

ashita.events.register('unload', 'squadchatter_unload', function ()
    send({ t = 'unload' });
    pcall(flush_out);
end);
