# PSScriptAnalyzer settings for the psscriptanalyzer pre-commit hook.
# These are interactive setup scripts run by a person, not a reusable module,
# so the rules aimed at module cmdlets are turned off.
@{
    Severity     = @('Error', 'Warning')
    ExcludeRules = @(
        # Coloured progress messages for the person running the script are intended.
        'PSAvoidUsingWriteHost',
        # Rules for published cmdlet names and -WhatIf support; these are
        # private helper functions inside a script.
        'PSUseApprovedVerbs',
        'PSUseSingularNouns',
        'PSUseShouldProcessForStateChangingFunctions'
    )
}
