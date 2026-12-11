import { useCallback, useEffect, useState } from 'react'
import { fetchHealth, type HealthResult } from './api'
import Shell from './components/Shell'
import HealthPage from './pages/HealthPage'

interface State {
  loading: boolean
  result: HealthResult | null
}

export default function App() {
  const [state, setState] = useState<State>({ loading: true, result: null })

  // Checks only on open and when the officer presses Check again (no automatic polling).
  // While checking, the old answer is hidden so it is never mistaken for the current state.
  const check = useCallback(async () => {
    setState({ loading: true, result: null })
    const result = await fetchHealth()
    setState({ loading: false, result })
  }, [])

  useEffect(() => {
    void check()
  }, [check])

  const networkMode = state.result?.kind === 'answer' ? state.result.body.network_mode : null

  return (
    <Shell networkMode={networkMode}>
      <HealthPage loading={state.loading} result={state.result} onCheck={() => void check()} />
    </Shell>
  )
}
