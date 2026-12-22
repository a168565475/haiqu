<#
恩特 CRM（Adaptive Server Anywhere 9）只读导出工具。
只执行 SELECT，不修改数据库；账号密码运行时输入，不写进脚本、不写进输出文件。

必须用 32 位 PowerShell（ASA 9 的 ODBC 驱动是 32 位）：
  $ps = "C:\Windows\SysWOW64\WindowsPowerShell\v1.0\powershell.exe"

第 1 步：导出表结构（只有表名、行数、字段名，没有客户数据）
  & $ps -ExecutionPolicy Bypass -File .\ente_export.ps1 -Mode schema -Database entusr
  & $ps -ExecutionPolicy Bypass -File .\ente_export.ps1 -Mode schema -Database entsys

第 2 步：导出指定表的数据，先用 -Top 20 试几行
  & $ps -ExecutionPolicy Bypass -File .\ente_export.ps1 -Mode data -Database entusr -Tables "DBA.表名1,DBA.表名2" -Top 20

输出目录默认 E:\ente_export，文件为 UTF-8（带 BOM）CSV。二进制字段（附件、图片）不导出。
#>
param(
    [ValidateSet('schema', 'data')][string]$Mode = 'schema',
    [ValidateSet('entusr', 'entsys')][string]$Database = 'entusr',
    [string]$Tables = '',
    [int]$Top = 0,
    [string]$OutDir = 'E:\ente_export',
    [string]$Server = 'entsoft'
)

$ErrorActionPreference = 'Stop'

if ([IntPtr]::Size -ne 4) {
    throw '请用 32 位 PowerShell 运行：C:\Windows\SysWOW64\WindowsPowerShell\v1.0\powershell.exe'
}

$SystemOwners = "'SYS','dbo','rs_systabgroup'"

function ConvertTo-CsvCell([string]$Text) {
    return '"' + $Text.Replace('"', '""') + '"'
}

function Get-SafeFileName([string]$Name) {
    return ($Name -replace '[\\/:*?"<>|]', '_')
}

function Export-ReaderToCsv($Reader, [string]$Path) {
    $encoding = New-Object System.Text.UTF8Encoding($true)
    $writer = New-Object System.IO.StreamWriter($Path, $false, $encoding)
    $count = 0
    try {
        $fieldCount = $Reader.FieldCount
        $header = New-Object 'string[]' $fieldCount
        for ($i = 0; $i -lt $fieldCount; $i++) {
            $header[$i] = ConvertTo-CsvCell $Reader.GetName($i)
        }
        $writer.WriteLine([string]::Join(',', $header))
        while ($Reader.Read()) {
            $cells = New-Object 'string[]' $fieldCount
            for ($i = 0; $i -lt $fieldCount; $i++) {
                if ($Reader.IsDBNull($i)) {
                    $cells[$i] = ''
                    continue
                }
                $value = $Reader.GetValue($i)
                if ($value -is [datetime]) {
                    $text = $value.ToString('yyyy-MM-dd HH:mm:ss')
                } elseif ($value -is [byte[]]) {
                    $text = ''
                } else {
                    $text = [string]$value
                }
                $cells[$i] = ConvertTo-CsvCell $text
            }
            $writer.WriteLine([string]::Join(',', $cells))
            $count++
            if ($count % 5000 -eq 0) {
                Write-Host "  已写 $count 行"
            }
        }
    } finally {
        $writer.Close()
    }
    return $count
}

function Invoke-ExportQuery($Connection, [string]$Sql, [string]$Path, [object[]]$Parameters = @()) {
    $command = $Connection.CreateCommand()
    $command.CommandText = $Sql
    $command.CommandTimeout = 0
    foreach ($p in $Parameters) {
        [void]$command.Parameters.AddWithValue('?', $p)
    }
    $reader = $command.ExecuteReader()
    try {
        return (Export-ReaderToCsv $reader $Path)
    } finally {
        $reader.Close()
    }
}

function Get-QueryRows($Connection, [string]$Sql, [object[]]$Parameters = @()) {
    $command = $Connection.CreateCommand()
    $command.CommandText = $Sql
    foreach ($p in $Parameters) {
        [void]$command.Parameters.AddWithValue('?', $p)
    }
    $table = New-Object System.Data.DataTable
    $adapter = New-Object System.Data.Odbc.OdbcDataAdapter($command)
    [void]$adapter.Fill($table)
    return ,$table
}

# ---- 连接（账号密码只在内存里）----
$uid = Read-Host '数据库用户名'
$secure = Read-Host '数据库密码（输入时不显示）' -AsSecureString
$bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
try {
    $plain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
} finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
}

$builder = New-Object System.Data.Odbc.OdbcConnectionStringBuilder
$builder.Driver = 'Adaptive Server Anywhere 9.0'
$builder['ENG'] = $Server
$builder['DBN'] = $Database
$builder['UID'] = $uid
$builder['PWD'] = $plain
$builder['CommLinks'] = 'ShMem,TCPIP'
$plain = $null

$connection = New-Object System.Data.Odbc.OdbcConnection($builder.ConnectionString)
$builder = $null
$connection.Open()
Write-Host "已连接：服务 $Server，数据库 $Database"

try {
    # 读未提交，不加读锁，避免影响正在使用恩特的人
    try {
        $option = $connection.CreateCommand()
        $option.CommandText = 'SET TEMPORARY OPTION isolation_level = 0'
        [void]$option.ExecuteNonQuery()
    } catch {
        Write-Host '提示：未能设置隔离级别，继续只读查询。'
    }

    try {
        $charset = (Get-QueryRows $connection "SELECT DB_PROPERTY('CharSet') AS cs").Rows[0].cs
        Write-Host "数据库字符集：$charset"
    } catch {
        Write-Host '提示：未能读取数据库字符集。'
    }

    [void](New-Item -ItemType Directory -Force -Path $OutDir)

    if ($Mode -eq 'schema') {
        $tablesPath = Join-Path $OutDir "$Database-tables.csv"
        $columnsPath = Join-Path $OutDir "$Database-columns.csv"

        $tableSql = @"
SELECT USER_NAME(t.creator) AS owner, t.table_name, t."count" AS row_count, t.remarks
FROM SYS.SYSTABLE t
WHERE t.table_type = 'BASE' AND USER_NAME(t.creator) NOT IN ($SystemOwners)
ORDER BY t."count" DESC
"@
        $columnSql = @"
SELECT USER_NAME(t.creator) AS owner, t.table_name, c.column_id, c.column_name,
       d.domain_name, c.width, c.scale, c.nulls, c.pkey, c.remarks
FROM SYS.SYSTABLE t
JOIN SYS.SYSCOLUMN c ON c.table_id = t.table_id
JOIN SYS.SYSDOMAIN d ON d.domain_id = c.domain_id
WHERE t.table_type = 'BASE' AND USER_NAME(t.creator) NOT IN ($SystemOwners)
ORDER BY t.table_name, c.column_id
"@
        $tableCount = Invoke-ExportQuery $connection $tableSql $tablesPath
        $columnCount = Invoke-ExportQuery $connection $columnSql $columnsPath
        Write-Host "表 $tableCount 张 → $tablesPath"
        Write-Host "字段 $columnCount 个 → $columnsPath"
        Write-Host ''
        Write-Host '行数最多的 40 张表：'
        Import-Csv -Path $tablesPath | Select-Object -First 40 owner, table_name, row_count, remarks | Format-Table -AutoSize | Out-String -Width 200 | Write-Host
    } else {
        $specs = @($Tables -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ })
        if ($specs.Count -eq 0) {
            throw '请用 -Tables 指定要导出的表，例如 -Tables "DBA.表名1,DBA.表名2"'
        }
        foreach ($spec in $specs) {
            if ($spec.Contains('.')) {
                $owner, $name = $spec -split '\.', 2
            } else {
                $name = $spec
                $owners = Get-QueryRows $connection "SELECT USER_NAME(creator) AS owner FROM SYS.SYSTABLE WHERE table_type = 'BASE' AND table_name = ?" @($name)
                if ($owners.Rows.Count -ne 1) {
                    throw "表 $name 找到 $($owners.Rows.Count) 个，请写成 所有者.表名"
                }
                $owner = $owners.Rows[0].owner
            }

            $columnSqlOne = @"
SELECT c.column_name, d.domain_name
FROM SYS.SYSTABLE t
JOIN SYS.SYSCOLUMN c ON c.table_id = t.table_id
JOIN SYS.SYSDOMAIN d ON d.domain_id = c.domain_id
WHERE t.table_type = 'BASE' AND t.table_name = ? AND USER_NAME(t.creator) = ?
ORDER BY c.column_id
"@
            $columns = Get-QueryRows $connection $columnSqlOne @($name, $owner)
            if ($columns.Rows.Count -eq 0) {
                throw "找不到表 $owner.$name"
            }

            $selected = @()
            $skipped = @()
            foreach ($row in $columns.Rows) {
                if ($row.domain_name -match 'binary|image|varbit') {
                    $skipped += $row.column_name
                } else {
                    $selected += '"' + $row.column_name.Replace('"', '""') + '"'
                }
            }
            if ($skipped.Count -gt 0) {
                Write-Host "  $owner.$name 跳过二进制字段：$($skipped -join ', ')"
            }

            $topClause = ''
            if ($Top -gt 0) { $topClause = "TOP $Top " }
            $sql = "SELECT $topClause$($selected -join ', ') FROM `"$owner`".`"$name`""
            $path = Join-Path $OutDir (Get-SafeFileName "$Database-$owner.$name.csv")
            $rowCount = Invoke-ExportQuery $connection $sql $path
            Write-Host "$owner.$name：$rowCount 行 → $path"
        }
    }
} finally {
    $connection.Close()
}
