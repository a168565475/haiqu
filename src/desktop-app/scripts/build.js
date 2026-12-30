'use strict'

const fs = require('node:fs')
const path = require('node:path')
const { spawn } = require('node:child_process')
const { once } = require('node:events')
const { createInterface } = require('node:readline')
const { stripVTControlCharacters } = require('node:util')
const { version } = require('../package.json')
const { parseErpUrl } = require('../dist-js/rules')

const root = path.resolve(__dirname, '..')
const file = path.join(root, 'config.json')
const dist = path.join(root, 'release')
const filename = 'haiqu-erp-setup-' + version + '.exe'
const installer = path.join(dist, filename)
const latest = path.join(dist, 'latest.yml')

async function runBuilder(onLine, origin) {
  // 由父进程独立判定结果，子进程只收到规范化后的站点地址。
  const command = require.resolve('electron-builder/cli.js')
  const child = spawn(process.execPath, [command, '--win', 'nsis', '--x64', '--publish', 'never'], {
    cwd: root, env: { ...process.env, ERP_URL: origin }, stdio: ['ignore', 'pipe', 'pipe']
  })
  for (const [input, output] of [[child.stdout, process.stdout], [child.stderr, process.stderr]]) {
    createInterface({ input }).on('line', line => {
      output.write(line + '\n')
      onLine(line)
    })
  }
  const [code] = await once(child, 'close')
  return code
}

// 只接受当前 builder 单个 x64 安装包的清单格式，核对新旧两种客户端用到的字段。
function checkManifest(text) {
  const fields = [...text.matchAll(/^(version|path|[ \t]+- url):[ \t]*(.*)$/gm)]
  const matches = (key, expected) => {
    const values = fields.filter(match => match[1].trim() === key)
    return values.length === 1 && values[0][2].trim() === expected
  }
  if (!/^files:[ \t]*$/m.test(text) || !matches('version', version) ||
      !matches('- url', filename) || !matches('path', filename)) {
    throw new Error('latest.yml 与本次安装包不符')
  }
}

async function buildWindows(files, build, url) {
  const origin = parseErpUrl(url)
  if (!origin.startsWith('https://')) throw new Error('正式包的 ERP_URL 必须使用 HTTPS')
  const stat = name => files.lstatSync(name, { throwIfNoEntry: false })
  const directory = stat(dist)
  if (directory && !directory.isDirectory()) throw new Error('release 必须是本工程的实际目录')
  if (stat(file)) throw new Error('已存在 config.json，请先核对来源')
  const old = [installer, installer + '.blockmap', latest].filter(target => {
    const entry = stat(target)
    if (entry && !entry.isFile()) throw new Error('release 中的安装包、blockmap 或清单不是普通文件')
    return !!entry
  })

  files.writeFileSync(file, JSON.stringify({ origin }) + '\n', { mode: 0o600, flag: 'wx' })
  try {
    for (const target of old) files.unlinkSync(target)
    let reportedError = false
    const code = await build(line => {
      const text = stripVTControlCharacters(line).trimStart()
      if (/^(?:[⨯✖×]|\[error\]|(?:npm )?(?:err!|error\b|fatal\b)|ERR_)|\bfailedTask=/i.test(text)) {
        reportedError = true
      }
    }, origin)
    if (code !== 0 || reportedError) throw new Error('electron-builder 打包失败，请检查上面的报错')
    const output = stat(installer)
    if (!output?.isFile()) throw new Error('release 没有生成安装包 ' + filename)
    if (output.size < 50 * 1024 * 1024) throw new Error('安装包小于 50 MB，不能使用')
    if (!stat(latest)?.isFile()) throw new Error('release 没有生成 latest.yml')
    checkManifest(files.readFileSync(latest, 'utf8'))
  } finally {
    files.unlinkSync(file)
  }
}

if (require.main === module) buildWindows(fs, runBuilder, process.env.ERP_URL).catch(error => {
  console.error(error.message)
  process.exitCode = 1
})

module.exports = { buildWindows }
