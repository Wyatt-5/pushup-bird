# 用 Windows 自带的离线中文识别引擎做"关键词监听"。
#
# 用法：
#   powershell -NoProfile -ExecutionPolicy Bypass -File asr_stream.ps1
#   powershell ... -File asr_stream.ps1 -WaveFile some.wav   # 用文件测试
#
# 输出协议（每行一条）：
#   READY             已就绪，正在听
#   RESULT:开始        识别到文字
#   ERROR:原因        失败

param(
    [string]$WaveFile = ""
)

# 输出统一用 UTF-8，避免子进程管道里中文乱码
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "Continue"

try {
    Add-Type -AssemblyName System.Speech
} catch {
    Write-Output "ERROR:add-type"
    exit 1
}

$zh = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() |
      Where-Object { $_.Culture.Name -eq "zh-CN" } |
      Select-Object -First 1

if (-not $zh) {
    Write-Output "ERROR:no-zh-recognizer"
    exit 1
}

$engine = New-Object System.Speech.Recognition.SpeechRecognitionEngine($zh)
$choices = New-Object System.Speech.Recognition.Choices
$choices.Add([string[]]@("开始", "开始游戏", "启动"))
$builder = New-Object System.Speech.Recognition.GrammarBuilder($choices)
# 必须把语法语言设成和识别器一致，否则 LoadGrammar 会报语言不匹配
$builder.Culture = $zh.Culture
$engine.LoadGrammar((New-Object System.Speech.Recognition.Grammar($builder)))

if ($WaveFile -ne "" -and (Test-Path $WaveFile)) {
    $engine.SetInputToWaveFile($WaveFile)
    $r = $engine.Recognize()
    if ($r -ne $null) {
        Write-Output ("RESULT:" + $r.Text)
    } else {
        Write-Output "RESULT:"
    }
    $engine.Dispose()
    exit 0
}

$engine.SetInputToDefaultAudioDevice()
Write-Output "READY"
[Console]::Out.Flush()

while ($true) {
    try {
        $r = $engine.Recognize([TimeSpan]::FromSeconds(3))
        if ($r -ne $null) {
            Write-Output ("RESULT:" + $r.Text)
            [Console]::Out.Flush()
        } else {
            Write-Output "TICK"
            [Console]::Out.Flush()
        }
    } catch {
        Start-Sleep -Milliseconds 300
    }
}
