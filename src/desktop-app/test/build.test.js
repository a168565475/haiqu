'use strict'

const test = require('node:test')
const assert = require('node:assert/strict')
const path = require('node:path')
const { version } = require('../package.json')
const { buildWindows } = require('../scripts/build')

const root = path.resolve(__dirname, '..')
const dist = path.join(root, 'release')
const filename = 'haiqu-erp-setup-' + version + '.exe'
const setup = path.join(dist, filename)
const latest = path.join(dist, 'latest.yml')
const config = path.join(root, 'config.json')
const minimum = 50 * 1024 * 1024
const origin = 'https://erp.example.com'
const manifest = 'version: ' + version + '\nfiles:\n  - url: ' + filename + '\n    size: 52428800\npath: ' + filename + '\n'

// 沿用样品的内存目录，不创建测试目录或安装包。
function example() {
  const entries = new Map([[dist, 'directory']])
  const files = {
    lstatSync(file) {
      if (!entries.has(file)) return undefined
      const value = entries.get(file)
      return {
        size: value, isDirectory: () => value === 'directory',
        isFile: () => typeof value === 'number' || (file === latest && value !== 'symlink')
      }
    },
    readFileSync(file) { return entries.get(file) },
    writeFileSync(file, data) { entries.set(file, data) },
    unlinkSync(file) { assert.ok(entries.delete(file), '重复删除或误删文件') }
  }
  return { entries, files }
}

test('先核对 ERP_URL，未给或非 HTTPS 都不动旧包', async () => {
  const { entries, files } = example()
  entries.set(setup, minimum)
  for (const url of [undefined, '', 'http://erp.example.com', 'http://localhost:8080']) {
    await assert.rejects(buildWindows(files, () => assert.fail(), url), /ERP_URL/)
  }
  assert.equal(entries.get(setup), minimum)
  assert.equal(entries.has(config), false)
})

test('只清理同版本包、blockmap 和旧清单，打包地址只带站点，恰好 50 MB 能过', async () => {
  const { entries, files } = example()
  const keep = [setup + '.bak', path.join(dist, '其他程序.exe'), path.join(dist, '旧版本.exe.blockmap')]
  for (const file of [setup, setup + '.blockmap', latest, ...keep]) entries.set(file, minimum + 1)
  await buildWindows(files, async (log, site) => {
    assert.equal(entries.has(setup), false)
    assert.equal(entries.has(setup + '.blockmap'), false)
    assert.equal(entries.has(latest), false)
    assert.equal(site, origin)
    assert.deepEqual(JSON.parse(entries.get(config)), { origin })
    log('  • building target=nsis')
    entries.set(setup, minimum)
    entries.set(latest, manifest)
    return 0
  }, origin + '/login?r=1')
  for (const file of keep) assert.equal(entries.get(file), minimum + 1)
  assert.equal(entries.get(setup), minimum)
  assert.equal(entries.has(config), false)
})

test('构建返回 0 仍拒绝旧包充数、没有安装包、160 KB 假包和不足 50 MB 的包', async () => {
  for (const size of [undefined, 160 * 1024, minimum - 1, 'symlink']) {
    const { entries, files } = example()
    entries.set(setup, minimum * 2)
    await assert.rejects(buildWindows(files, async () => {
      if (size !== undefined) entries.set(setup, size)
      entries.set(latest, manifest)
      return 0
    }, origin), /安装包/)
    assert.equal(entries.has(config), false)
  }
})

test('必须重新生成 latest.yml，版本、files.url 和 path 都要匹配', async () => {
  for (const data of [undefined, 'symlink', '<html>维护中</html>', manifest.replace(version, '0.0.1'),
    manifest.replace('url: ', 'url: old-'), manifest.replace('path: ', 'path: wrong-'), manifest + 'path: bad.exe\n']) {
    const { entries, files } = example()
    entries.set(latest, manifest)
    await assert.rejects(buildWindows(files, async () => {
      entries.set(setup, minimum)
      if (data !== undefined) entries.set(latest, data)
      return 0
    }, origin), /latest.yml/)
    assert.equal(entries.has(config), false)
  }
})

test('即使安装包足够大，构建报错、异常退出或被终止也必须失败', async () => {
  for (const [code, line] of [
    [1, ''], [null, ''], [0, '  \x1b[31m⨯\x1b[0m wine is required'],
    [0, 'Error: spawn npm ENOENT'], [0, 'npm ERR! missing'], [0, '  ⨯ cannot execute  failedTask=build']
  ]) {
    const { entries, files } = example()
    await assert.rejects(buildWindows(files, async log => {
      entries.set(setup, minimum * 2)
      entries.set(latest, manifest)
      log(line)
      return code
    }, origin), /electron-builder/)
    assert.equal(entries.has(config), false)
  }
  const { entries, files } = example()
  await assert.rejects(buildWindows(files, async () => { throw new Error('ENOENT') }, origin), /ENOENT/)
  assert.equal(entries.has(config), false)
})

test('release 指向别处或已有配置时，不清理或覆盖原文件', async () => {
  for (const file of [dist, latest, config]) {
    const { entries, files } = example()
    entries.set(file, 'symlink')
    entries.set(setup, minimum)
    await assert.rejects(buildWindows(files, async () => 0, origin), /release|config.json/)
    assert.equal(entries.get(setup), minimum)
    assert.equal(entries.get(file), 'symlink')
  }
})
