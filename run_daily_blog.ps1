$ErrorActionPreference = "Stop"
$LogFile = "C:\Users\user\Dev\playground-Jev\daily_blog_runner.log"

function Write-Log($msg) {
    $now = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    "[$now] $msg" | Out-File -FilePath $LogFile -Append -Encoding utf8
    Write-Host "[$now] $msg"
}

function Invoke-NativeLogged {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [Parameter(Mandatory = $true)][string]$ErrorMessage
    )

    $prevPref = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & $FilePath @Arguments 2>&1 | ForEach-Object { $_.ToString() } | Out-File -FilePath $LogFile -Append -Encoding utf8
        $exitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prevPref
    }

    if ($exitCode -ne 0) {
        throw "$ErrorMessage (コード: $exitCode)"
    }
}

function Invoke-WithYagi469Auth {
    param(
        [Parameter(Mandatory = $true)][scriptblock]$Action
    )

    $previousUser = $null
    $prevPref = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $statusLines = & gh auth status 2>&1
        $currentCandidate = $null
        foreach ($line in $statusLines) {
            $text = $line.ToString()
            if ($text -match "Logged in to github\.com account (\S+)") {
                $currentCandidate = $Matches[1]
            } elseif ($text -match "Active account:\s*true" -and $currentCandidate) {
                $previousUser = $currentCandidate
                break
            }
        }
    } finally {
        $ErrorActionPreference = $prevPref
    }

    $switched = $false
    if ($previousUser -and $previousUser -ne "yagi469") {
        Invoke-NativeLogged -FilePath "gh" -Arguments @("auth", "switch", "--user", "yagi469") -ErrorMessage "gh アカウントを yagi469 へ切り替える処理に失敗しました"
        $switched = $true
    }

    try {
        & $Action
    } finally {
        if ($switched) {
            $prevRestorePref = $ErrorActionPreference
            $ErrorActionPreference = "Continue"
            try {
                & gh auth switch --user $previousUser 2>&1 | ForEach-Object { $_.ToString() } | Out-File -FilePath $LogFile -Append -Encoding utf8
            } finally {
                $ErrorActionPreference = $prevRestorePref
            }
        }
    }
}

Write-Log "========================================"
Write-Log "毎朝のブログ自動生成を開始します..."

try {
    # 1. yagibrary を最新化
    Set-Location "C:\Users\user\Dev\yagibrary"
    Write-Log "yagibrary を最新化中 (git pull --rebase)..."
    Invoke-WithYagi469Auth {
        Invoke-NativeLogged -FilePath "git" -Arguments @("pull", "--rebase", "--autostash", "origin", "master") -ErrorMessage "yagibrary の git pull に失敗しました"
    }

    # 2. playground-Jev で記事生成
    Set-Location "C:\Users\user\Dev\playground-Jev"
    Write-Log "記事生成パイプラインを実行中..."
    Invoke-NativeLogged -FilePath "C:\Users\user\Dev\playground-Jev\.venv\Scripts\python.exe" -Arguments @("-u", "daily_paper_blogger.py", "--queue") -ErrorMessage "記事生成パイプラインでエラーが発生しました"

    # 3. yagibrary にコミット＆プッシュ
    Set-Location "C:\Users\user\Dev\yagibrary"
    Invoke-NativeLogged -FilePath "git" -Arguments @("add", "src/content/posts", "docs/book_queue.json") -ErrorMessage "git add に失敗しました"

    $status = git status --porcelain src/content/posts docs/book_queue.json
    if ($status) {
        $today = Get-Date -Format "yyyy-MM-dd"
        Invoke-NativeLogged -FilePath "git" -Arguments @("commit", "-m", "post: auto-generate blog article for $today") -ErrorMessage "git commit に失敗しました"
        Invoke-WithYagi469Auth {
            Invoke-NativeLogged -FilePath "git" -Arguments @("push", "origin", "master") -ErrorMessage "git push に失敗しました"
        }
        Write-Log "✅ 記事のプッシュが完了しました。"
    } else {
        Write-Log "ℹ️ 新規記事の生成はありませんでした。"
    }

    Write-Log "タスクが正常に終了しました。"
} catch {
    Write-Log "❌ エラー: $_"
    exit 1
}
