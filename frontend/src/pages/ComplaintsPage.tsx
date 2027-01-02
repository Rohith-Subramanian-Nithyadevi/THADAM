// Complaints (design document 2026-12-31): first the Excel files, in a table; then the table of the file that was opened,
// or of every file. The address says which one is on screen, so Back, a reload and a copied link all land on the same view.
import { useLocation } from '../app/router'
import type { Me } from '../api'
import FileTable from './FileTable'
import ComplaintTable from './ComplaintTable'

const FILTERS = ['show', 'find', 'high', 'offset']

export default function ComplaintsPage({ me }: { me: Me }) {
  const { search } = useLocation()
  const file = search.get('file') ?? ''
  if (/^[0-9]{1,15}$/.test(file)) return <ComplaintTable key={file} me={me} file={file} />
  // Links from the Dashboard and the search name a filter and no file: they mean every file.
  if (file === 'all' || FILTERS.some((k) => search.has(k))) return <ComplaintTable key="all" me={me} file={null} />
  return <FileTable me={me} />
}
