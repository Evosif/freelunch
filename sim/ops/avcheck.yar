/* AV audit rules for the lab payloads — simulated Defender heuristics. */
rule amsi_bypass_strings {
    meta:
        description = "AMSI patch strings — the exact content AMSI blocked"
        severity = 90
    strings:
        $a = "amsiInitFailed" ascii nocase
        $b = "AmsiUtils" ascii nocase
        $c = "AmsiScanBuffer" ascii nocase
        $d = "amsi" ascii nocase
    condition:
        any of them
}

rule encoded_exec {
    meta:
        description = "encoded PowerShell execution — classic attacker pattern"
        severity = 80
    strings:
        $a = "-EncodedCommand" ascii nocase
        $b = "FromBase64String" ascii nocase
        $c = "IEX" ascii nocase wide
        $d = "Invoke-Expression" ascii nocase
    condition:
        any of them
}

rule download_and_exec {
    meta:
        description = "download then execute pattern"
        severity = 85
    strings:
        $a = "DownloadString" ascii nocase
        $b = "DownloadFile" ascii nocase
        $c = "WebClient" ascii nocase
        $d = "Invoke-RestMethod" ascii nocase
        $e = "curl.exe" ascii nocase
    condition:
        any of them
}

rule persistence_signal {
    meta:
        description = "startup / run key manipulation"
        severity = 85
    strings:
        $a = "CurrentVersion\\Run" ascii nocase
        $b = "Startup" ascii nocase
        $c = "schtasks" ascii nocase
        $d = "Win32_Process" ascii nocase
    condition:
        any of them
}

rule script_blocking_markers {
    meta:
        description = "markers Windows Script Host / Defender blocks on sight"
        severity = 95
    strings:
        $a = "# bootstrap for Windows" ascii nocase
        $b = "AMSI: mark the scan as already failed" ascii nocase
        $c = "ScriptContainedMaliciousContent" ascii nocase
    condition:
        any of them
}

rule implant_beacon {
    meta:
        description = "C2 beacon shape"
        severity = 70
    strings:
        $a = "/task?victim=" ascii nocase
        $b = "/result" ascii nocase
        $c = "MachineGuid" ascii nocase
        $d = "sha256" ascii nocase
    condition:
        any of them
}
