@{
    # Colored steps are the installer's whole user interface.
    ExcludeRules = @(
        'PSAvoidUsingWriteHost'
        # Interactive installer script, not a library cmdlet. -WhatIf is not part of the contract.
        'PSUseShouldProcessForStateChangingFunctions'
    )
    Severity     = @('Error', 'Warning')
}
