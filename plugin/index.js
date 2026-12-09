/**
 * pump-kb MCP connection — Host half.
 *
 * 这个包不再在 cordis.patch.yml 里钉死一条 dsh-mcp-client 行，而是把服务器登记给
 * DSH 的 MCP 管理器（ctx.mcpManager）。好处是连接参数成为本插件自己的 Config，
 * 由 DSH 的设置表单读写：`volatile()` 字段会出现在 settings 的命名空间里，
 * 浏览器半边（client.js）据此渲染图形化配置页，改完即时重连，不用改 YAML、不用重装。
 *
 * 三个约定：
 *   - 行 id（pump-kb-mcp）与包名分开：设置表单按“包名#行 id”定位页面；
 *   - serverName 固定为 pump，`mcp__pump__*` 才能保持不变（历史与权限规则依赖它）；
 *   - 令牌只存 DSH 凭据，配置里放的是凭据名，展开由 mcp-client 完成。
 *
 * 关于 import：本包是 link 进 profile 的，真实路径在仓库里，裸包名
 * （@deepseek-ai/schemastery）按 Node 规则解析不到 DSH 安装目录，只能按安装路径去取。
 * 安装目录有三个来源，依次尝试——只认环境变量是不够的：DSH_INSTALL_DIR 是给
 * shell 用的托管变量，宿主进程自己不一定有。
 *
 * 取到的是 lib/index.mjs（Loader 用的同一份 ESM 入口），不是 index.cjs：
 * 两份 schemastery 实例会让 schema 的 instanceof / 内部判断对不上。
 * 全失败就退化成“没有图形配置”，连接照常工作。
 */
import { existsSync } from 'node:fs'
import { createRequire } from 'node:module'
import { dirname, join } from 'node:path'
import { pathToFileURL } from 'node:url'

/** 固定契约：改这个名字会让 mcp__pump__* 全部失效。 */
const SERVER = 'pump'

/**
 * 默认地址留空：仓库里不放任何真实服务器地址，第一次使用在插件页的图形配置里填。
 * 文档与提示里的 `https://203.0.113.10/mcp` 是 RFC 5737 的文档示例网段，不是真实主机。
 */
const DEFAULT_URL = ''

/** 令牌所在的 DSH 凭据名；插件页的「访问令牌」写的就是这一条。 */
const DEFAULT_REF = 'PUMP_KB_TOKEN'

export const name = 'pump-kb-mcp'

/** 需要 MCP 管理器才能在 apply 里登记服务器。 */
export const inject = ['mcpManager']

/**
 * DSH 安装里 CLI 包目录的候选路径（`.../node_modules/@deepseek-ai/dsh`）。
 * @returns {string[]} 存在的候选，按可信度排序。
 */
function installCandidates() {
  const out = []
  const fromEnv = String(process.env.DSH_INSTALL_DIR || '').trim()
  if (fromEnv) out.push(fromEnv)
  const resources = String(process.resourcesPath || '').trim()
  if (resources) out.push(join(resources, 'app.asar', 'dsh', 'node_modules', '@deepseek-ai', 'dsh'))
  const exe = String(process.execPath || '').trim()
  if (exe) out.push(join(dirname(exe), 'resources', 'app.asar', 'dsh', 'node_modules', '@deepseek-ai', 'dsh'))
  const seen = new Set()
  return out.filter((dir) => {
    const key = dir.toLowerCase()
    if (seen.has(key) || !existsSync(join(dir, 'package.json'))) return false
    seen.add(key)
    return true
  })
}

/**
 * 从 DSH 安装目录取 schemastery，优先与 Loader 共享同一个 ESM 实例。
 * @returns {Promise<object | null>} schemastery 模块，取不到时为 null。
 */
async function loadSchema() {
  const candidates = installCandidates()
  if (candidates.length === 0) {
    console.error('[pump-kb] 找不到 DSH 安装目录，配置表单不可用')
    return null
  }

  for (const dir of candidates) {
    const anchor = join(dir, 'package.json')
    try {
      const cjs = createRequire(anchor).resolve('@deepseek-ai/schemastery')
      const esm = cjs.replace(/([\\/])index\.cjs$/, '$1index.mjs')
      if (esm === cjs) continue
      const mod = await import(pathToFileURL(esm).href)
      return mod.default ?? mod
    } catch {
      // 这个锚点不行，试下一个
    }
  }

  // 退路：CJS 入口。能跑，但可能与 Loader 的 schemastery 是两份实例
  try {
    const mod = createRequire(join(candidates[0], 'package.json'))('@deepseek-ai/schemastery')
    return mod.default ?? mod
  } catch (err) {
    console.error(`[pump-kb] 取不到 schemastery，配置表单不可用：${err && err.message ? err.message : err}`)
    return null
  }
}

const z = await loadSchema()

/**
 * 连接参数。全部 volatile：volatile 字段才会被投影成 settings 命名空间，
 * 设置页因此有东西可渲染，而且写入后不必重启插件（本插件自己重登记）。
 */
export const Config = z ? z.object({
  url: z.string().default(DEFAULT_URL).volatile()
    .description('MCP 服务地址，例如 https://203.0.113.10/mcp'),
  tokenRef: z.string().default(DEFAULT_REF).volatile()
    .description('令牌的凭据名。一般不用改：令牌本身在插件页的「访问令牌」里填，写进这条凭据'),
  startupTimeoutMs: z.number().step(1).min(1000).default(60000).volatile()
    .description('连接并完成首次工具发现的超时（毫秒）'),
  toolCallTimeoutMs: z.number().step(1).min(1000).default(180000).volatile()
    .description('单次工具调用的超时（毫秒）；get_figure 会回传整张插图，别调太小'),
}) : undefined

/**
 * 读取 Config 字段。
 * volatile 字段在运行时是带 get() 的引用，非 volatile 是普通值——两种都兼容。
 * @param {unknown} field 运行时字段。
 * @param {unknown} fallback 字段缺失时的兜底值。
 * @returns {unknown} 当前值。
 */
function read(field, fallback) {
  if (field && typeof field.get === 'function') return field.get()
  return field === undefined ? fallback : field
}

/**
 * 由 Config 生成 mcp-manager 的条目。
 * @param {object} config 运行时 Config。
 * @returns {object} 登记条目。
 */
function entryOf(config) {
  const tokenRef = refOf(read(config.tokenRef, DEFAULT_REF))
  return {
    transport: 'streamable-http',
    url: String(read(config.url, DEFAULT_URL) || '').trim(),
    // 凭据模板由 mcp-client 在连接时展开，配置里不出现明文
    headers: { Authorization: 'Bearer ${credential:' + tokenRef + '}' },
    startupTimeoutMs: Number(read(config.startupTimeoutMs, 60000)) || 60000,
    toolCallTimeoutMs: Number(read(config.toolCallTimeoutMs, 180000)) || 180000,
  }
}

/**
 * 规整凭据名。
 *
 * 历史原因：早期版本的字段提示不够清楚，有人把令牌本身粘进了「凭据名」，于是配置里留下
 * 一串 43 字符的随机文本。凭据名是短标识符，一长串就是令牌，这里直接回落到默认名，
 * 免得拼出 `Bearer ${credential:pJgE...}` 这种永远解析不到的模板。
 * @param {unknown} value 配置里的原值。
 * @returns {string} 可用的凭据名。
 */
function refOf(value) {
  const ref = String(value === undefined || value === null ? '' : value).trim()
  if (!ref) return DEFAULT_REF
  const looksLikeName = ref.length < 32 && /^[A-Za-z0-9_][A-Za-z0-9_.-]*$/.test(ref)
  return looksLikeName ? ref : DEFAULT_REF
}

/**
 * 挂载连接：把服务器登记给 MCP 管理器，设置页改完参数后重登记以重建连接。
 * @param {object} ctx 插件上下文。
 * @param {object} config 运行时 Config。
 */
export function apply(ctx, config) {
  /** @type {null | (() => void)} */
  let dispose = null
  let last = ''

  const mount = () => {
    const entry = entryOf(config)
    if (!entry.url) {
      // 地址被清空 = 用户想断开：必须撤掉旧登记，否则旧连接会一直留在管理器里
      if (dispose) {
        dispose()
        dispose = null
        last = ''
      }
      console.error('[pump-kb] 还没填服务地址，MCP 服务未登记——去插件页打开本插件的「配置」填上')
      return
    }
    const snapshot = JSON.stringify(entry)
    // 任何一条设置被写回都会触发 loader/volatile-update；与本插件无关的改动应当忽略
    if (snapshot === last) return
    try {
      if (dispose) {
        dispose()
        dispose = null
      }
      dispose = ctx.mcpManager.register(SERVER, entry)
      last = snapshot
    } catch (err) {
      console.error(`[pump-kb] 登记 MCP 服务失败：${err && err.message ? err.message : err}`)
    }
  }

  mount()
  ctx.on('loader/volatile-update', mount)
  ctx.effect(() => () => {
    if (dispose) dispose()
    dispose = null
  })
}
