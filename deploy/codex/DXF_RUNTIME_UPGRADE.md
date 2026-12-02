# 专属 DXF 执行端升级（待批准执行）

本轮只完成本地源码、离线依赖和发布工件准备。以下远端命令尚未执行；用户当前授权是本地开发。此方案只针对 `/opt/haiqu-erp/ai-verification/runtime-local-erp` 和现有 `haiqu-erp-codex-local-erp`，不更新服务器 ERP 服务、数据库、前端或生产 worker。

## 职责与兼容边界

ERP 上传原始 DXF 与人工参数、跟踪任务、接收完整结果并在用户确认后回填对应面料行。Codex 在隔离任务目录实际调用 inspect_source、search_layout、finalize_layout，完成读取、排料、无重叠验证、单耗和整张 SVG/DXF。ERP 不执行几何算法，没有旧的本地基准降级路径。

新协议要求 action=nest、schema_version=2、capability=nest_tools_v1。旧服务缺字段或仅旧 nest 能力时明确拒绝派发；不能把连接状态或模型自述当作成功。登录和所选模型保持现有行为；旧 Excel discover/extract 动作已退役。artifact 逐件核对 operation/generation/boot/name、长度及 SHA256；源文件最多 5 MiB，产物每件最多 8 MiB，总帧最多 16 MiB。

## 精确变更范围

- 新增专用版本目录：`runtime-local-erp/dxf-releases/<bundle_sha256>/`，存放校验后的源码、离线 wheels、归属标记、前后回执；不覆盖原 source、owner.json 或安装记录。
- 新镜像：`haiqu-erp-codex-runtime:0.165.0-dxf-<sha前12位>`。固定 Codex 0.165.0 和既有 Python 基础镜像 ID；构建 `--pull=false --network=none`，pip 使用 `--no-index --require-hashes`，不在服务器下载依赖。
- 仅替换专属容器 `haiqu-erp-codex-local-erp`。旧容器停机后保留为 `haiqu-erp-codex-local-erp-before-<sha前12位>`，旧镜像不删。账号目录 `/opt/haiqu-erp/ai-verification/state/codex`、同一 inode 的 login.lock 和原 socket 目录继续使用；不读取或改写账号文件内容。
- 代理、网络和服务器 ERP 所有服务保持不变。新容器继续 UID10001、只读根、无公开端口、禁用提权、768 MiB/1 CPU/64 PID。768 MiB 下真实 AppServer+模型+80片同时运行的容量仍为 **UNKNOWN**；本地几何探针和离线依赖检查不替代该项。
- 本机 bridge 需要重新启动才加载当前 transport.py；远端传输 helper 从公开代码经 SSH 标准输入驻内存运行，不另装 SSH 密钥或账号资料。

`server_runtime_install.py` 是首次安装器，原有“目标必须不存在”保护保留，不能在现有服务上跳过保护重跑。新的 `server_runtime_upgrade.py` 独立处理已有服务升级。纯源码包约 338 KiB，离线 wheels 约 30.7 MB；新发布包单独限制 64 MiB、严格白名单、普通文件、逐件摘要，未放宽首次安装的 512 KiB 界限。

## 本地冻结和审阅

已登记发布交付目录 `qa/bom_dxf_executor_20261105/release`。构建脚本只读源码和已核对 wheels，不联网、不运行 Docker、不覆盖已有输出目录：

```powershell
Set-Location 'E:\workspace\_project\project001_haiqu_ERP_CRM'
$python = 'C:/Users/Administrator/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe'
& $python -B deploy/codex/build_runtime_release.py
```

输出 release.tar、release_manifest.json、release_receipt.json、两个维护源码和 remote_upgrade.py。后者仅将这两个经审核的公开维护模块装入远端 Python 内存，无需先把执行脚本写到未知服务器目录。执行前以 release_receipt.json 核对所有文件 SHA256，发布只使用这份冻结工件；工作区后续改动不自动混入本包。最终包 SHA 和字节数以该回执及本任务交付报告为准。

本次冻结包为 31,088,640 字节，SHA256 `56ee23f9886b4ff183aba3fe5039ff451bee6d42c0a516ed588d10b94b896e79`；内存执行 loader SHA256 `7a66efec73a9e10df3d37c7ec47d67b40dde4b0f0ec01ccdbadd0938f1743209`。对应新镜像标签后缀和原容器保留名后缀为 `56ee23f9886b`。审批时把这两个摘要和该目录绑定；不能用同一审批换成其他包。

## 获准后执行：先检查、准备和构建

复用既有受审 SSH helper；不要读取 credential 文件。以下 PowerShell 变量不含凭据：

```powershell
$python = 'C:/Users/Administrator/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe'
$ssh = 'E:/CodexData/.codex/skills/bushu/scripts/ssh.py'
$release = 'E:/workspace/_project/project001_haiqu_ERP_CRM/qa/bom_dxf_executor_20261105/release'
$receipt = Get-Content -Raw -LiteralPath "$release/release_receipt.json" | ConvertFrom-Json
$bundleSha = $receipt.bundle_sha256
if ($bundleSha -notmatch '^[a-f0-9]{64}$') { throw 'Invalid bundle SHA256' }
foreach ($file in $receipt.files.PSObject.Properties) {
    $actual = (Get-FileHash -Algorithm SHA256 -LiteralPath "$release/$($file.Name)").Hash.ToLowerInvariant()
    if ($actual -ne $file.Value.sha256) { throw "Artifact changed: $($file.Name)" }
}
$loader = "$release/remote_upgrade.py"
& $python $ssh run --command 'python3 -I -B - --action inspect' --stdin-file $loader
if ($LASTEXITCODE -ne 0) { throw 'Preflight blocked' }
& $python $ssh run --command "python3 -I -B - --action prepare --bundle-sha256 $bundleSha" --stdin-file $loader
if ($LASTEXITCODE -ne 0) { throw 'Prepare blocked' }
$incoming = "/opt/haiqu-erp/ai-verification/runtime-local-erp/dxf-releases/$bundleSha/incoming/release.tar"
& $python $ssh --timeout 180 put "$release/release.tar" $incoming
if ($LASTEXITCODE -ne 0) { throw 'Upload failed; inspect remote before retry' }
& $python $ssh run --command "chmod 600 '$incoming'"
if ($LASTEXITCODE -ne 0) { throw 'Upload permissions failed' }
& $python $ssh --timeout 720 run --command "python3 -I -B - --action stage --bundle-sha256 $bundleSha" --stdin-file $loader
if ($LASTEXITCODE -ne 0) { throw 'Stage failed; old runtime is unchanged' }
```

inspect 只读核验固定容器、镜像 ID、mount、网络成员、代理和锁元数据；不读取 auth.json，不刷新账号或调用模型。prepare 建独占版本目录。stage 验证整个包及每件文件、离线构建新镜像，并在无账号、无网络的一次性容器实际导入 ezdxf/Shapely、核验 CLI 版本；这能检查目标 Linux ABI，不能证明真实模型排料成功。准备和构建不停止现有 runtime；若检查时有活跃操作，脚本显式阻断，等待其正常结束。

## 获准后执行：暂停本机派发，再切换

先在本机确认任务队列无活跃操作、所有成功结果已领取落库。记录本机 `codex-worker`、`bom-nesting-worker` 与桥原先是否运行，然后停止这两个派发 worker 和桥，保持停止直到远端切换验证结束。不能只读一次远端 status 就切换：否则 worker 可能在空闲检查后立即发出新任务。

```powershell
docker compose -f compose.yml -f deploy/codex/compose.local-remote.yml ps codex-worker bom-nesting-worker
docker compose -f compose.yml -f deploy/codex/compose.local-remote.yml stop codex-worker bom-nesting-worker
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\deploy\codex\local_codex_bridge.ps1 -Action Stop
& $python $ssh --timeout 300 run --command "python3 -I -B - --action activate --bundle-sha256 $bundleSha" --stdin-file $loader
```

只有 `ACTIVATED` 才是基础设施切换成功：脚本重新比较准备时的旧容器/镜像/boot/锁 inode，先持久化切换意图，再停止原容器、保留原容器和创建新容器。新服务必须 CLI=0.165.0、无活动操作、capabilities 含 nest_tools_v1、隔离配置和锁 inode 都一致。失败会尝试恢复确切旧容器，回执区分 restored_previous 与 rollback_error；没有伪成功。命令超时后先查本次 activation/created 回执和实际容器 ID，不盲目重跑 activate。

切换确认后只恢复此前确实运行的本机服务和桥；不要启动原本停用的服务。例如两者此前均运行时：

```powershell
docker compose -f compose.yml -f deploy/codex/compose.local-remote.yml up -d --no-build --no-deps codex-worker bom-nesting-worker
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\deploy\codex\local_codex_bridge.ps1 -Action Start
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\deploy\codex\local_codex_bridge.ps1 -Action Status
```

## 回退及后续验收

回退前同样暂停本机上述两个 worker 与桥、确认没有正在执行或尚未领取的任务。使用同一冻结 loader 和 SHA：

```powershell
& $python $ssh --timeout 300 run --command "python3 -I -B - --action rollback --bundle-sha256 $bundleSha" --stdin-file $loader
```

回退按已记录旧容器 ID/镜像 ID 和本次新容器 ID/镜像/标签核对；仅停止并移除本次创建的新容器，恢复原容器，不删除镜像、源码、账号、回执或业务文件。进程中断时可从 activation-started.json/created.json 恢复；遇到未知同名容器或身份漂移即阻断，不能猜测删除。若报告 rollback_error，先保留现场检查，不能恢复派发掩盖失败。

真实验收仍需要用原始 DXF 完成 extract 和 nest 两个模型任务，核对实际 tool_calls、SVG/DXF 整张图、无重叠结果、单耗和用户确认回填；同时记录 768 MiB 内存下 OOM/峰值占用。status 可达、离线导入通过、capability 出现都不能替代业务验收。失败/取消/超时/旧结果的保护必须保留。所有远端新增版本目录、输入包、镜像、旧容器为正式发布与回退资料，本方案不做清理或 prune。
