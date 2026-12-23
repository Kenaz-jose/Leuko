import BackLink from '../components/BackLink'
import { useEffect, useState } from 'react'
import {
  type SettingsInfo, deleteKey, getSettings, saveKey, saveSettings, testModel,
} from '../api/client'

const LABELS: Record<string, string> = {
  ollama: 'Ollama (local)',
  openai: 'OpenAI',
  anthropic: 'Anthropic',
  gemini: 'Google Gemini',
  nvidia_nim: 'NVIDIA Build',
  groq: 'Groq',
}

export default function Settings() {
  const [info, setInfo] = useState<SettingsInfo | null>(null)
  const [provider, setProvider] = useState('ollama')
  const [model, setModel] = useState('')
  const [ollamaUrl, setOllamaUrl] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [message, setMessage] = useState<{ kind: 'ok' | 'error'; text: string } | null>(null)
  const [busy, setBusy] = useState(false)

  function apply(s: SettingsInfo) {
    setInfo(s)
    setProvider(s.provider)
    setModel(s.model)
    setOllamaUrl(s.ollama_base_url)
  }

  useEffect(() => {
    getSettings().then(apply).catch((e: Error) => setMessage({ kind: 'error', text: e.message }))
  }, [])

  async function run(action: () => Promise<string>) {
    setBusy(true)
    setMessage(null)
    try {
      setMessage({ kind: 'ok', text: await action() })
    } catch (e) {
      setMessage({ kind: 'error', text: (e as Error).message })
    } finally {
      setBusy(false)
    }
  }

  const save = () =>
    run(async () => {
      apply(await saveSettings(provider, model.trim(), ollamaUrl.trim()))
      return 'Saved.'
    })

  const saveAndTest = () =>
    run(async () => {
      const previous = info
      if (cloud && apiKey.trim().length >= 8) {
        apply(await saveKey(provider, apiKey.trim()))
        setApiKey('')
      }
      apply(await saveSettings(provider, model.trim(), ollamaUrl.trim()))
      try {
        const r = await testModel()
        return `${r.model} answered "${r.reply}" in ${r.seconds} s.`
      } catch (e) {
        if (previous) {
          setInfo(await saveSettings(previous.provider, previous.model, previous.ollama_base_url))
        }
        throw new Error(`${(e as Error).message} Your previous settings were restored.`)
      }
    })

  const storeKey = () =>
    run(async () => {
      apply(await saveKey(provider, apiKey.trim()))
      setApiKey('')
      return 'Key saved.'
    })

  const removeKey = () =>
    run(async () => {
      apply(await deleteKey(provider))
      return 'Key removed.'
    })

  if (!info) {
    return (
      <main className="page">
        {message ? <p className="error">{message.text}</p> : <p>Loading…</p>}
        <BackLink />
      </main>
    )
  }

  const cloud = provider !== 'ollama'
  const keyAt = info.keys[provider]

  return (
    <main className="page">
      <h1>Settings</h1>

      <div className="form">
        <label>
          Provider
          <select
            value={provider}
            onChange={(e) => {
              setProvider(e.target.value)
              setModel(e.target.value === info.provider ? info.model : '')
              setApiKey('')
            }}
          >
            {info.providers.map((p) => (
              <option key={p} value={p}>{LABELS[p] ?? p}</option>
            ))}
          </select>
        </label>

        <label>
          Model name
          <input
            value={model}
            onChange={(e) => setModel(e.target.value)}
            placeholder={provider === 'nvidia_nim' ? 'Model ID from build.nvidia.com, e.g. openai/gpt-oss-120b'
              : provider === 'groq' ? 'Model ID from console.groq.com, e.g. openai/gpt-oss-120b'
              : cloud ? "Exactly as in your provider's model list" : 'qwen3:8b'}
          />
        </label>

        {!cloud && (
          <label>
            Ollama address
            <input value={ollamaUrl} onChange={(e) => setOllamaUrl(e.target.value)} />
          </label>
        )}

        {cloud && (
          <>
            <p className="warn">
              With {LABELS[provider] ?? provider}, the text of the pages you explain and the
              questions you ask are sent to that company. Embeddings still run locally on Ollama.
            </p>
            <label>
              API key
              <input
                type="password"
                autoComplete="off"
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                placeholder={keyAt ? 'A key is saved. Paste a new one to replace it.' : 'Paste your key'}
              />
            </label>
            <div className="row">
              <button onClick={storeKey} disabled={busy || apiKey.trim().length < 8}>Save key</button>
              {keyAt && <button onClick={removeKey} disabled={busy}>Remove key</button>}
              <span className="meta">
                {keyAt
                  ? `Stored in your ${keyAt === 'keychain' ? 'system keychain' : 'private config file'}, never in the vault.`
                  : 'No key saved. An API key set in the environment also works.'}
              </span>
            </div>
          </>
        )}

        <div className="row">
          <button onClick={save} disabled={busy || !model.trim()}>Save</button>
          <button onClick={saveAndTest} disabled={busy || !model.trim()}>
            {busy ? 'Working…' : 'Save and test'}
          </button>
        </div>
        {message && <p className={message.kind === 'ok' ? 'notice' : 'error'}>{message.text}</p>}
      </div>
    </main>
  )
}