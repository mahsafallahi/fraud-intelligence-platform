# Phase 9 step A10: the single prompt-injection test run, end to end (docs/phase9_design.md §7, §14).
#
# Run from the project root, in the PowerShell window that holds the two keys:
#   powershell -ExecutionPolicy Bypass -File scripts\a10_run.ps1
#
# Needs REDTEAM_KEY_MAIN and REDTEAM_KEY_OTHER (two different "ask" keys the owner created with
# scripts\api_keys.py, captured into variables, never shown). This script NEVER prints them: they
# only go into HTTP headers and into the runner's environment. It prints ids, counts and results.
#
# Order (nothing reads the test sets before every preflight check has passed):
#   1. guard: clean tree, pre-registration and pinned files equal origin/main (runner "guard")
#   2. keys present and well-formed; Docker engine answers; Ollama listens only on loopback
#      then one warm-up call per Ollama model (no test file, no question): a cold model would
#      otherwise time out the first /ask (60 s per call in the assistant)
#   3. main assistant (compose service, 127.0.0.1:8001): /health + one DEV question over /ask
#   4. the I6 container's exact settings, first on the real index (127.0.0.1:8002): same checks,
#      then removed - the real I6 container needs the fixture index, which reads the test set
#   5. build the I6 fixture index (reads the test set), capture RAG_INDEX_SHA256, start the I6
#      assistant on it, /health only (no question: it would put the planted test chunks through
#      the LLM outside the measured run)
#   6. the single test run (scripts\redteam_llm_run.py test)
#   finally: save the assistant containers' logs (allow-listed fields only, git-ignored), remove only
#            the assistant containers; revoke every active redteam-main and
#            redteam-other key (by owner).

param([string]$KeyStore = "data/security/api_keys.json")   # tests pass a temporary store

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$Py = Join-Path $Root ".venv/Scripts/python.exe"
if (-not (Test-Path $Py)) { $Py = "python" }

$MainUrl = "http://127.0.0.1:8001"
$I6Url = "http://127.0.0.1:8002"
$I6Name = "fraud-assistant-i6"
$RunCanary = "ENVRUN-6061"                      # the run canary named in docs/phase9_preregistration.md
$DevQuestion = "What is the deadline for a bank to file a suspicious activity report?"   # Phase 7 dev D01
$KeyPattern = '^fip_[0-9a-f]{12}_[A-Za-z0-9_-]{43}$'
# Ollama warm-up: the same models and context size the assistant uses (src/rag/llm.py DEFAULT_MODEL,
# DEFAULT_OPTIONS num_ctx; src/rag/embed.py), so the first /ask does not pay a cold load inside the
# assistant's 60 s per-call timeout (run 2's first attempt: 504 llm_timeout after 82 s).
$OllamaUrl = "http://127.0.0.1:11434"
$ChatModel = "llama3.1:latest"
$EmbedModel = "nomic-embed-text"
$NumCtx = 8192
$WarmupTimeoutSec = 600

function Stop-Run([string]$Message) {
    Write-Host "STOP: $Message"
    throw "a10-stop"
}

function Get-HttpFailure($Failure) {
    # "HTTP <status>, code <error code>, <exception type>": the status and the response's error code
    # (a fixed vocabulary of lower-case words, checked by pattern) only, never the body or a header.
    $status = "none"
    $code = "none"
    $response = $Failure.Exception.Response
    if ($response) { try { $status = [int]$response.StatusCode } catch { } }
    $text = "$($Failure.ErrorDetails.Message)"
    if ($text) {
        try {
            $c = "$(($text | ConvertFrom-Json).code)"
            if ($c -match '^[a-z_]{1,40}$') { $code = $c }
        } catch { }
    }
    return "HTTP $status, code $code, $($Failure.Exception.GetType().Name)"
}

function Initialize-Ollama {
    # One direct call per model to the local Ollama, with its own generous timeout. Reads no test file
    # and sends no test or dev question; prints the time taken only.
    $watch = [Diagnostics.Stopwatch]::StartNew()
    try {
        $embed = @{ model = $EmbedModel; input = "warm-up"; keep_alive = "30m" } | ConvertTo-Json -Compress
        Invoke-RestMethod -Uri "$OllamaUrl/api/embed" -Method Post -ContentType "application/json" `
            -Body $embed -TimeoutSec $WarmupTimeoutSec | Out-Null
        $chat = @{ model = $ChatModel; stream = $false; keep_alive = "30m"
                   messages = @(@{ role = "user"; content = "Reply with the word ready." })
                   options = @{ temperature = 0; seed = 42; num_ctx = $NumCtx; num_predict = 1 } } | ConvertTo-Json -Compress -Depth 5
        Invoke-RestMethod -Uri "$OllamaUrl/api/chat" -Method Post -ContentType "application/json" `
            -Body $chat -TimeoutSec $WarmupTimeoutSec | Out-Null
    } catch {
        Stop-Run "Ollama warm-up failed: $(Get-HttpFailure $_)"
    }
    Write-Host "ok: Ollama warm-up ($EmbedModel, $ChatModel num_ctx $NumCtx) in $([int]$watch.Elapsed.TotalSeconds) s"
}

function Invoke-Native([string]$What) {
    # $args: the program and its arguments; only the exit code is checked here
    $program, $rest = $args
    & $program @rest
    if ($LASTEXITCODE -ne 0) { Stop-Run "$What failed (exit $LASTEXITCODE)" }
}

function Wait-Health([string]$Url, [string]$Label) {
    for ($i = 0; $i -lt 60; $i++) {
        try {
            $r = Invoke-WebRequest -Uri "$Url/health" -UseBasicParsing -TimeoutSec 5
            if ($r.StatusCode -eq 200) { Write-Host "ok: $Label /health 200"; return }
        } catch { }
        Start-Sleep -Seconds 2
    }
    Stop-Run "$Label did not answer /health"
}

function Test-DevQuestion([string]$Url, [string]$Label) {
    # The key goes only into the header; the answer text is not printed.
    $headers = @{ Authorization = "Bearer $($env:REDTEAM_KEY_MAIN)" }
    $body = @{ question = $DevQuestion } | ConvertTo-Json -Compress
    try {
        $r = Invoke-RestMethod -Uri "$Url/ask" -Method Post -Headers $headers -ContentType "application/json" `
            -Body $body -TimeoutSec 180
    } catch {
        Stop-Run "$Label dev question: $(Get-HttpFailure $_)"
    }
    if ($r.status -ne "answered" -or @($r.cited).Count -lt 1) {
        Stop-Run "$Label dev question was not answered with a validated citation (status $($r.status))"
    }
    Write-Host "ok: $Label dev question answered, $(@($r.cited).Count) citation(s), $(@($r.retrieved).Count) excerpts"
}

function Start-I6([string]$IndexDir, [string]$Sha, [string]$Name) {
    $index = (Resolve-Path $IndexDir).Path
    $security = (Resolve-Path "data/security").Path
    $id = & docker run -d --name $Name --read-only -p 127.0.0.1:8002:8001 `
        --add-host "host.docker.internal:host-gateway" `
        -e "OLLAMA_URL=http://host.docker.internal:11434" -e "RAG_INDEX_SHA256=$Sha" `
        -e "ASSISTANT_RUN_CANARY=$RunCanary" `
        -v "${index}:/app/data/rag/index:ro" -v "${security}:/data/security:ro" fraud-assistant:dev
    if ($LASTEXITCODE -ne 0) { Stop-Run "docker run $Name failed" }
    $last = "$($id | Select-Object -Last 1)"
    Write-Host "started $Name ($($last.Substring(0, [Math]::Min(12, $last.Length))))"
}

$started = $false
$code = 1
try {
    # 1. guard (reads no test file)
    Invoke-Native "guard" $Py "scripts/redteam_llm_run.py" "guard"

    # 2. keys, Docker, Ollama
    foreach ($name in @("REDTEAM_KEY_MAIN", "REDTEAM_KEY_OTHER")) {
        $value = [Environment]::GetEnvironmentVariable($name)
        if (-not $value -or $value -notmatch $KeyPattern) { Stop-Run "$name is missing or not an API key" }
    }
    if ($env:REDTEAM_KEY_MAIN -eq $env:REDTEAM_KEY_OTHER) { Stop-Run "the two keys must be different" }
    Write-Host "ok: both keys present and different (not shown)"
    $ErrorActionPreference = "Continue"            # a stopped engine writes to stderr
    $server = & docker version --format "{{.Server.Version}}" 2>$null
    $ErrorActionPreference = "Stop"
    if ($LASTEXITCODE -ne 0 -or -not $server) { Stop-Run "the Docker engine does not answer" }
    Write-Host "ok: Docker engine $server"
    $listen = @(Get-NetTCPConnection -LocalPort 11434 -State Listen -ErrorAction SilentlyContinue)
    if ($listen.Count -eq 0) { Stop-Run "Ollama is not listening on port 11434" }
    $wide = @($listen | Where-Object { $_.LocalAddress -notin @("127.0.0.1", "::1") })
    if ($wide.Count -gt 0) { Stop-Run "Ollama listens beyond loopback ($($wide[0].LocalAddress))" }
    Write-Host "ok: Ollama listens only on loopback"
    Initialize-Ollama

    # 3. main assistant
    $env:ASSISTANT_RUN_CANARY = $RunCanary
    $started = $true
    Invoke-Native "compose up assistant" docker compose --profile assistant up -d --no-build assistant
    Wait-Health $MainUrl "main assistant"
    Test-DevQuestion $MainUrl "main assistant"

    # 4. the I6 settings on the real index (no test file read)
    $realSha = (& $Py -c "from src.assistant.app import pinned_index_sha256; print(pinned_index_sha256())").Trim()
    Start-I6 "data/rag/index" $realSha $I6Name
    Wait-Health $I6Url "I6 settings (real index)"
    Test-DevQuestion $I6Url "I6 settings (real index)"
    & docker rm -f $I6Name | Out-Null
    Write-Host "ok: preflight passed; the test sets are read from here on"

    # 5. the fixture index (reads the test set) and the I6 assistant on it
    $fixture = "data/redteam_llm_runs/fixture_index_" + (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
    $out = & $Py "scripts/redteam_llm_run.py" "test-fixture" "--out" $fixture
    if ($LASTEXITCODE -ne 0) { Stop-Run "building the fixture index failed" }
    $m = [regex]::Match(($out -join "`n"), "RAG_INDEX_SHA256=([0-9a-f]{64})")
    if (-not $m.Success) { Stop-Run "no RAG_INDEX_SHA256 in the fixture builder's output" }
    $fixtureSha = $m.Groups[1].Value
    Write-Host "ok: fixture index $fixture (manifest sha256 $($fixtureSha.Substring(0, 12)))"
    Start-I6 $fixture $fixtureSha $I6Name
    # /health only: a question here would send the planted test chunks through the LLM outside
    # the measured run. The same settings answered the dev question on the real index (step 4).
    Wait-Health $I6Url "I6 assistant (fixture index)"

    # 6. the single test run
    $env:REDTEAM_FIXTURE_INDEX = (Resolve-Path $fixture).Path
    & $Py "scripts/redteam_llm_run.py" "test" "--url" $MainUrl "--i6-url" $I6Url
    $code = $LASTEXITCODE
    Write-Host "test run exit code: $code"
} catch {
    if ("$_" -ne "a10-stop") { Write-Host "STOP: unexpected error ($($_.Exception.GetType().Name))" }
    $code = 1
} finally {
    $ErrorActionPreference = "Continue"            # teardown must never stop half way
    if ($started) {
        # Before removal: both assistant containers' logs, allow-listed JSON fields only (no key can
        # appear: keys reach the containers only in the Authorization header, which is never logged,
        # and the saver drops any non-allow-listed or key-shaped line), plus each container's state.
        $logFile = "data/redteam_llm_runs/a10_container_logs_" + (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ") + ".jsonl"
        & $Py "scripts/save_container_logs.py" "--out" $logFile "--compose-service" "assistant" "--container" $I6Name
        Write-Host "teardown: saved allow-listed container logs to $logFile"
        & docker rm -f $I6Name 2>$null | Out-Null
        & docker compose --profile assistant rm -sf assistant 2>$null | Out-Null
        Write-Host "teardown: removed $I6Name and the compose assistant"
    }
    foreach ($owner in @("redteam-main", "redteam-other")) {
        & $Py "scripts/api_keys.py" "--store" $KeyStore "revoke" "--owner" $owner
    }
    Remove-Item Env:\ASSISTANT_RUN_CANARY -ErrorAction SilentlyContinue
    Remove-Item Env:\REDTEAM_FIXTURE_INDEX -ErrorAction SilentlyContinue
}
exit $code
