#requires -Version 7.0
# 设计演算。部署、质量百分制得分、预算单位、上下文千 token 数和耗时均为虚构。
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$catalog = @(
    [pscustomobject]@{Id='A'; Domain='personal'; Window=32; Price=2; P95=2; Score=@{gap=93; conflict=81}}
    [pscustomobject]@{Id='B'; Domain='personal'; Window=96; Price=7; P95=4; Score=@{gap=94; conflict=96}}
    [pscustomobject]@{Id='C'; Domain='company';  Window=32; Price=3; P95=5; Score=@{gap=90}}
)
function Get-ExamplePlan {
    param($Task='gap', $Domain='personal', $Size=8, $Budget=10, $Limit=10,
          $Failure='none', $Tool='snapshot', [switch]$CliAllowed)
    if ($Domain -notin 'personal','company' -or $Task -notin 'exact','gap','conflict') { return 'rejected' }
    if ($Tool -eq 'denied') { return 'denied' }
    if ($Tool -eq 'mcp-down' -and $CliAllowed) { $Tool='cli' }
    if ($Tool -notin 'cli','snapshot','mcp') { return 'unverified' }
    if ($Task -eq 'exact') { return "$Tool/rules" }
    $path = @($Tool)
    for ($i=0; $i -lt 2; $i++) {
        $pool = @($catalog | Where-Object {
            $_.Domain -eq $Domain -and $_.Window -ge $Size -and $_.Score.ContainsKey($Task) -and
            $_.Price -le $Budget -and $_.P95 -le $Limit -and $_.Id -notin $path
        })
        if (!$pool.Count) { break }
        $best = ($pool | ForEach-Object { $_.Score[$Task] } | Measure-Object -Maximum).Maximum
        $pick = $pool | Where-Object { $_.Score[$Task] -ge ($best - 2) } |
            Sort-Object Price,P95,Id | Select-Object -First 1
        $path += $pick.Id
        if ($i -eq 1 -or $Failure -eq 'none') { return ($path -join '/') }
        if ($Failure -ne 'limited') { return (($path + 'stop') -join '/') }
        # 假设首轮消费达到预留上限。
        $Budget -= $pick.Price
        $Limit -= $pick.P95
    }
    return (($path + 'rules-only') -join '/')
}
$cases = @(
    @{Title='数值回读不请求模型'; Params=@{Task='exact'}; Expected='snapshot/rules'}
    @{Title='质量相近时选择低价'; Params=@{}; Expected='snapshot/A'}
    @{Title='同一输入改查冲突'; Params=@{Task='conflict'}; Expected='snapshot/B'}
    @{Title='长文排除短窗口'; Params=@{Size=48}; Expected='snapshot/B'}
    @{Title='公司材料只走获准部署'; Params=@{Domain='company'}; Expected='snapshot/C'}
    @{Title='公司材料不跨域回退'; Params=@{Domain='company'; Failure='limited'}; Expected='snapshot/C/rules-only'}
    @{Title='首选限流且剩余预算充足'; Params=@{Failure='limited'}; Expected='snapshot/A/B'}
    @{Title='扣费后不足以回退'; Params=@{Failure='limited'; Budget=8}; Expected='snapshot/A/rules-only'}
    @{Title='模型授权拒绝后停止'; Params=@{Failure='denied'}; Expected='snapshot/A/stop'}
    @{Title='工具明确拒绝不得绕行'; Params=@{Tool='denied'; CliAllowed=$true}; Expected='denied'}
    @{Title='工具离线且有等价授权'; Params=@{Tool='mcp-down'; CliAllowed=$true}; Expected='cli/A'}
    @{Title='没有授权的等价工具'; Params=@{Tool='mcp-down'}; Expected='unverified'}
    @{Title='未知域拒绝'; Params=@{Domain='unknown'}; Expected='rejected'}
    @{Title='无合格的时延'; Params=@{Limit=1}; Expected='snapshot/rules-only'}
)
foreach ($case in $cases) {
    $params = $case.Params
    $actual = Get-ExamplePlan @params
    if ($actual -ne $case.Expected) { throw "$($case.Title) 预期 $($case.Expected) 实际 $actual" }
    Write-Output "OK  $($case.Title) -> $actual"
}
Write-Output "$($cases.Count) 个离线设计样例通过"
