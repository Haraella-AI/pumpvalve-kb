/**
 * pump-kb MCP connection — browser half.
 *
 * 在「插件」页里给本插件这一行加一个图形化配置页。两块内容：
 *
 *   1. 配置字段（地址、两个超时）走 DSH 的 settings 表单：`props.form.state` 读、
 *      `form.mutate(ops, revision)` 写，落到 profile 的 cordis.patch.yml。
 *   2. 访问令牌走凭据库：`ctx.remote.credentials.set(ref, value)`。**令牌不进配置文件**，
 *      和「设置 → 模型」里填 API 密钥是同一条路——配置里只有凭据名，值在
 *      $DSH_HOME/.credentials.yaml，写完 mcp-manager 会自动重连，不用重启。
 *
 * 不引第三方 UI 包：只需要 React 和几个原生控件。
 */
window.__ModuleLoader__.load({
  id: '@local/pump-kb-mcp-connection',
  factory(require) {
    const React = require('react')
    const h = React.createElement

    /** 字典命名空间，与 index.js 的包名区分开。 */
    const NS = 'pumpKbConfig'

    /** 与宿主半边的 DEFAULT_REF 保持一致。 */
    const DEFAULT_REF = 'PUMP_KB_TOKEN'

    const zh = {
      title: '泵阀知识库连接',
      summary: '配置 MCP 服务地址、访问令牌与超时',
      url: '服务地址',
      urlHint: '形如 https://203.0.113.10/mcp，末尾带 /mcp（示例地址，填你自己的服务器）',
      token: '访问令牌',
      tokenHint: '服务器的 PUMP_KB_TOKEN。保存后写进 DSH 凭据，不进配置文件。',
      tokenPlaceholder: '粘贴令牌；留空表示不修改',
      tokenSave: '保存令牌',
      tokenClear: '清除令牌',
      tokenSaved: '令牌已保存，连接正在重建',
      tokenCleared: '令牌已清除',
      tokenEmpty: '先粘贴令牌',
      tokenConfigured: '已设置',
      tokenMissing: '未设置',
      tokenSource: '来源',
      tokenMasked: '预览',
      startupTimeoutMs: '连接超时（毫秒）',
      startupTimeoutHint: '连接并完成首次工具发现的预算，网络慢可调大',
      toolCallTimeoutMs: '工具调用超时（毫秒）',
      toolCallTimeoutHint: '检索类调用要等索引加载，get_figure 还会回传整张插图',
      save: '保存',
      discard: '撤销修改',
      reset: '恢复默认',
      saved: '已保存，连接正在重建',
      current: '当前生效',
      unavailable: '配置项没有加载成功：宿主没有把这一行的 Config 投影成设置表单。先看「设置 → 插件 → 插件列表」里有没有本插件的失败信息，再重启一次 DSH。',
      credentialUnavailable: '这个宿主没有提供凭据服务，无法保存令牌',
      notWritable: '当前 profile 只读，无法保存',
      dirty: '有未保存的修改',
    }

    const en = {
      title: 'Pump knowledge base connection',
      summary: 'Endpoint, access token and timeouts for the pump knowledge base MCP server',
      url: 'Endpoint',
      urlHint: 'For example https://203.0.113.10/mcp — replace it with your own server',
      token: 'Access token',
      tokenHint: 'The server-side PUMP_KB_TOKEN. Saved into DSH credentials, never into configuration.',
      tokenPlaceholder: 'Paste the token; leave empty to keep the current one',
      tokenSave: 'Save token',
      tokenClear: 'Clear token',
      tokenSaved: 'Token saved; reconnecting',
      tokenCleared: 'Token cleared',
      tokenEmpty: 'Paste a token first',
      tokenConfigured: 'Set',
      tokenMissing: 'Not set',
      tokenSource: 'source',
      tokenMasked: 'preview',
      startupTimeoutMs: 'Startup timeout (ms)',
      startupTimeoutHint: 'Budget for connecting and the first tool discovery',
      toolCallTimeoutMs: 'Tool call timeout (ms)',
      toolCallTimeoutHint: 'Retrieval waits for the index; get_figure returns a whole plate',
      save: 'Save',
      discard: 'Discard',
      reset: 'Restore defaults',
      saved: 'Saved; reconnecting',
      current: 'In effect',
      unavailable: 'The Host did not project this row\'s Config into a settings form. Check Settings → Plugins → Plugin list for a failure, then restart DSH.',
      credentialUnavailable: 'This Host has no credential service; the token cannot be saved',
      notWritable: 'This profile is read-only',
      dirty: 'Unsaved changes',
    }

    /** 走配置的字段。令牌不在这里——它进凭据库。 */
    const URL_FIELD = { key: 'url', label: 'url', hint: 'urlHint', text: true, width: '100%' }

    /** 两个超时排在最末：先定连哪个服务器，再调连接预算。 */
    const TIMEOUT_FIELDS = [
      { key: 'startupTimeoutMs', label: 'startupTimeoutMs', hint: 'startupTimeoutHint', text: false, width: '220px' },
      { key: 'toolCallTimeoutMs', label: 'toolCallTimeoutMs', hint: 'toolCallTimeoutHint', text: false, width: '220px' },
    ]

    const DEFAULTS = { url: '', startupTimeoutMs: 60000, toolCallTimeoutMs: 180000 }

    const styles = {
      wrap: { display: 'flex', flexDirection: 'column', gap: '14px', maxWidth: '640px' },
      field: { display: 'flex', flexDirection: 'column', gap: '4px' },
      label: { fontSize: '13px', fontWeight: 600 },
      hint: { fontSize: '12px', opacity: 0.65, lineHeight: 1.45 },
      input: {
        font: 'inherit', fontSize: '13px', padding: '6px 8px', borderRadius: '6px',
        color: 'inherit', background: 'transparent',
        border: '1px solid color-mix(in srgb, currentColor 28%, transparent)',
      },
      actions: { display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' },
      button: {
        font: 'inherit', fontSize: '13px', padding: '5px 12px', borderRadius: '6px',
        cursor: 'pointer', color: 'inherit', background: 'transparent',
        border: '1px solid color-mix(in srgb, currentColor 32%, transparent)',
      },
      primary: {
        font: 'inherit', fontSize: '13px', padding: '5px 14px', borderRadius: '6px',
        cursor: 'pointer', color: 'inherit',
        background: 'color-mix(in srgb, currentColor 12%, transparent)',
        border: '1px solid color-mix(in srgb, currentColor 38%, transparent)',
      },
      note: { fontSize: '12px', opacity: 0.75 },
      warn: { fontSize: '12px', lineHeight: 1.45, opacity: 0.95, paddingLeft: '8px', borderLeft: '2px solid currentColor' },
      code: { fontFamily: 'ui-monospace, SFMono-Regular, Consolas, monospace', fontSize: '12px' },
      divider: { height: '1px', background: 'color-mix(in srgb, currentColor 15%, transparent)' },
    }

    /**
     * 把快照里的值转成输入框文本。
     * @param {unknown} value 快照值。
     * @returns {string} 文本。
     */
    function textOf(value) {
      return value === undefined || value === null ? '' : String(value)
    }

    /**
     * 规整凭据名，与宿主半边 refOf 保持同一规则。
     * @param {unknown} value 配置里的 tokenRef。
     * @returns {string} 凭据名。
     */
    function refOf(value) {
      const ref = textOf(value).trim()
      if (!ref) return DEFAULT_REF
      return ref.length < 32 && /^[A-Za-z0-9_][A-Za-z0-9_.-]*$/.test(ref) ? ref : DEFAULT_REF
    }

    /**
     * 配置行：地址与超时走配置表单，令牌走凭据库。
     * @param {object} props 插件页给的属性：view、form、t、api（ctx.remote.credentials）。
     * @returns {object} React 元素。
     */
    function ConfigPage(props) {
      const t = props.t || ((key) => key)
      const api = props.api
      const form = props.form
      const state = form && form.state ? form.state : null
      const live = state && state.value ? state.value : {}
      const refName = refOf(live.tokenRef)

      const [draft, setDraft] = React.useState(null)
      const [token, setToken] = React.useState('')
      const [cred, setCred] = React.useState({ status: 'loading' })
      const [notice, setNotice] = React.useState('')
      const [busy, setBusy] = React.useState(false)

      // 外部写入（或热重载）后丢掉本地草稿，免得旧值盖掉新值
      const liveKey = [live.url, live.startupTimeoutMs, live.toolCallTimeoutMs].join('\u0000')
      React.useEffect(() => { setDraft(null) }, [liveKey])

      // 读凭据状态：只拿「是否已设置 / 掩码 / 来源」，值永远不会回到浏览器
      React.useEffect(() => {
        if (!api || typeof api.describe !== 'function') {
          setCred({ status: 'unavailable' })
          return undefined
        }
        let alive = true
        api.describe([refName]).then((res) => {
          if (!alive) return
          if (res && res.ok) setCred({ status: 'ready', info: (res.value || {})[refName] })
          else setCred({ status: 'error', message: (res && res.error && res.error.message) || 'describe failed' })
        }, (err) => {
          if (alive) setCred({ status: 'error', message: String((err && err.message) || err) })
        })
        return () => { alive = false }
      }, [refName, api])

      if (props.view === 'summary') return h('span', null, t('summary'))
      if (!state) return h('p', { style: styles.note }, t('unavailable'))

      const writable = state.writable !== false
      const view = draft || {
        url: textOf(live.url),
        startupTimeoutMs: textOf(live.startupTimeoutMs),
        toolCallTimeoutMs: textOf(live.toolCallTimeoutMs),
      }

      const edit = (key) => (event) => {
        setNotice('')
        setDraft({ ...view, [key]: event.target.value })
      }

      const submitConfig = async () => {
        setBusy(true)
        setNotice('')
        try {
          await form.mutate([
            { op: 'set', path: ['url'], value: view.url.trim() },
            { op: 'set', path: ['tokenRef'], value: refName },
            { op: 'set', path: ['startupTimeoutMs'], value: Number(view.startupTimeoutMs) || DEFAULTS.startupTimeoutMs },
            { op: 'set', path: ['toolCallTimeoutMs'], value: Number(view.toolCallTimeoutMs) || DEFAULTS.toolCallTimeoutMs },
          ], state.revision)
          setDraft(null)
          setNotice(t('saved'))
        } catch (err) {
          setNotice(String((err && err.message) || err))
        } finally {
          setBusy(false)
        }
      }

      const reloadCred = async () => {
        if (!api || typeof api.describe !== 'function') return
        const res = await api.describe([refName])
        if (res && res.ok) setCred({ status: 'ready', info: (res.value || {})[refName] })
      }

      const saveToken = async () => {
        const value = token.trim()
        if (!value) { setNotice(t('tokenEmpty')); return }
        if (!api || typeof api.set !== 'function') { setNotice(t('credentialUnavailable')); return }
        setBusy(true)
        setNotice('')
        try {
          const res = await api.set(refName, value)
          if (!res || !res.ok) {
            setNotice((res && res.error && res.error.message) || t('credentialUnavailable'))
            return
          }
          setToken('')
          setNotice(t('tokenSaved'))
          await reloadCred()
        } catch (err) {
          setNotice(String((err && err.message) || err))
        } finally {
          setBusy(false)
        }
      }

      const clearToken = async () => {
        if (!api || typeof api.unset !== 'function') { setNotice(t('credentialUnavailable')); return }
        setBusy(true)
        setNotice('')
        try {
          const res = await api.unset(refName)
          if (res && !res.ok) {
            setNotice((res.error && res.error.message) || t('credentialUnavailable'))
            return
          }
          setNotice(t('tokenCleared'))
          await reloadCred()
        } catch (err) {
          setNotice(String((err && err.message) || err))
        } finally {
          setBusy(false)
        }
      }

      const info = cred.status === 'ready' ? cred.info : undefined
      const hasToken = Boolean(info && info.configured)
      const credLine = cred.status === 'loading' ? '…'
        : cred.status === 'unavailable' ? t('credentialUnavailable')
        : cred.status === 'error' ? cred.message
        : hasToken
          ? t('tokenConfigured')
            + (info.masked ? '（' + t('tokenMasked') + '：' + info.masked + '）' : '')
            + (info.source ? ' · ' + t('tokenSource') + '：' + info.source : '')
          : t('tokenMissing')

      /** 一个配置字段：标签、输入框、提示。 */
      const fieldNode = (field) => h('label', { key: field.key, style: styles.field },
        h('span', { style: styles.label }, t(field.label)),
        h('input', {
          type: field.text ? 'text' : 'number',
          value: view[field.key],
          spellCheck: false,
          disabled: !writable || busy,
          onChange: edit(field.key),
          style: { ...styles.input, width: field.width },
        }),
        h('span', { style: styles.hint }, t(field.hint)),
      )

      return h('div', { style: styles.wrap },
        // 先地址、后令牌：地址决定连哪台服务器，令牌是这个地址的凭据
        fieldNode(URL_FIELD),

        // 令牌：写凭据库，不写配置
        h('div', { style: styles.field },
          h('span', { style: styles.label }, t('token')),
          h('input', {
            type: 'password',
            value: token,
            spellCheck: false,
            autoComplete: 'off',
            disabled: !writable || busy,
            placeholder: t('tokenPlaceholder'),
            onChange: (event) => { setNotice(''); setToken(event.target.value) },
            style: { ...styles.input, width: '100%' },
          }),
          h('span', { style: styles.hint }, t('tokenHint')),
          h('div', { style: styles.actions },
            h('button', {
              type: 'button', style: styles.primary,
              disabled: !writable || busy || token.trim().length === 0,
              onClick: saveToken,
            }, t('tokenSave')),
            h('button', {
              type: 'button', style: styles.button,
              disabled: !writable || busy || !hasToken,
              onClick: clearToken,
            }, t('tokenClear')),
            h('span', { style: styles.note }, credLine),
          ),
        ),
        h('div', { style: styles.divider }),

        TIMEOUT_FIELDS.map(fieldNode),
        h('div', { style: styles.actions },
          h('button', {
            type: 'button', style: styles.primary,
            disabled: !writable || busy || draft === null,
            onClick: submitConfig,
          }, t('save')),
          h('button', {
            type: 'button', style: styles.button,
            disabled: !writable || busy || draft === null,
            onClick: () => { setDraft(null); setNotice('') },
          }, t('discard')),
          h('button', {
            type: 'button', style: styles.button,
            disabled: !writable || busy,
            onClick: async () => {
              setBusy(true)
              setNotice('')
              try {
                const ops = Object.keys(DEFAULTS).map((key) => ({ op: 'unset', path: [key] }))
                ops.push({ op: 'unset', path: ['tokenRef'] })
                await form.mutate(ops, state.revision)
                setDraft(null)
                setNotice(t('saved'))
              } catch (err) {
                setNotice(String((err && err.message) || err))
              } finally {
                setBusy(false)
              }
            },
          }, t('reset')),
        ),
        h('p', { style: styles.note },
          t('current') + '：',
          h('span', { style: styles.code }, textOf(live.url) || '—'),
        ),
        !writable ? h('p', { style: styles.note }, t('notWritable')) : null,
        notice ? h('p', { style: styles.note }, notice) : null,
      )
    }

    return {
      inject: ['slots', 'locale', 'remote', 'remote.credentials'],
      /**
       * 注册字典与配置页。
       * @param {object} ctx 浏览器插件上下文。
       */
      apply(ctx) {
        ctx.effect(() => ctx.locale.register(NS, { zh, en }), 'pump-kb: dictionaries')
        const t = ctx.locale.bind(NS)
        const api = ctx.remote && ctx.remote.credentials
        // 插槽会给 props.t，但字典没注册成功时它是空的：兜一层，保证文案不退化成键名
        const Localized = (props) => h(ConfigPage, { ...props, t: props.t || t, api })
        ctx.slots.inject('plugins.row.config', () => ctx.slots.register({
          name: 'plugins.row.config',
          // 键 = 「包名#行 id」，与 cordis.patch.yml 里的行对应；对不上就不出「配置」入口
          key: '@local/pump-kb-mcp-connection#pump-kb-mcp',
          locale: NS,
        }, Localized))
      },
    }
  },
})
