import { useEffect, useRef, useState } from 'react'
import {
  buildHistoryReportUrl,
  historyDownload,
  historyError,
  historyGet,
  HISTORY_STATUS_LABELS,
  type AttendanceStatus,
  type HistoryBreakdown,
  type HistoryFilters,
  type HistoryStatistics,
} from './historyApi'
import './AttendanceReport.css'

function Breakdown({
  title,
  firstColumn,
  rows,
}: {
  title: string
  firstColumn: string
  rows: HistoryBreakdown[]
}) {
  return (
    <details className="history-breakdown">
      <summary>
        {title} ({rows.length})
      </summary>
      {rows.length === 0 ? (
        <p className="history-muted">Nenhum registro.</p>
      ) : (
        <div
          className="history-breakdown-scroll"
          role="region"
          aria-label={title}
          tabIndex={0}
        >
          <table>
            <thead>
              <tr>
                <th scope="col">{firstColumn}</th>
                <th scope="col">Presenças</th>
                <th scope="col">Crianças únicas</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.key}>
                  <td>{row.label}</td>
                  <td>{row.attendance_count}</td>
                  <td>{row.unique_children}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </details>
  )
}

export default function AttendanceReport({
  accessToken,
  filters,
}: {
  accessToken: string
  filters: HistoryFilters
}) {
  const [statistics, setStatistics] = useState<HistoryStatistics | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reload, setReload] = useState(0)
  const [downloading, setDownloading] = useState<'csv' | 'xlsx' | null>(null)
  const [downloadError, setDownloadError] = useState<string | null>(null)
  const downloadController = useRef<AbortController | null>(null)
  const statisticsUrl = buildHistoryReportUrl(filters, 'statistics')

  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      try {
        const result = await historyGet<HistoryStatistics>(
          accessToken,
          statisticsUrl,
          controller.signal,
        )
        if (!controller.signal.aborted) setStatistics(result)
      } catch (err) {
        if (!controller.signal.aborted) {
          setError(
            historyError(err, 'Não foi possível calcular os indicadores.'),
          )
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }
    void load()
    return () => controller.abort()
  }, [accessToken, statisticsUrl, reload])

  useEffect(() => {
    return () => downloadController.current?.abort()
  }, [])

  function refresh() {
    setLoading(true)
    setStatistics(null)
    setError(null)
    setReload((previous) => previous + 1)
  }

  async function download(format: 'csv' | 'xlsx') {
    if (downloadController.current) return
    const controller = new AbortController()
    downloadController.current = controller
    setDownloading(format)
    setDownloadError(null)
    try {
      const blob = await historyDownload(
        accessToken,
        buildHistoryReportUrl(filters, format),
        controller.signal,
      )
      if (controller.signal.aborted) return

      const url = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = `presencas.${format}`
      document.body.appendChild(anchor)
      try {
        anchor.click()
      } finally {
        anchor.remove()
        window.setTimeout(() => URL.revokeObjectURL(url), 1000)
      }
    } catch (err) {
      if (!controller.signal.aborted) {
        setDownloadError(
          historyError(err, 'Não foi possível exportar o histórico.'),
        )
      }
    } finally {
      if (downloadController.current === controller) {
        downloadController.current = null
        if (!controller.signal.aborted) setDownloading(null)
      }
    }
  }

  const statuses: AttendanceStatus[] = [
    'present',
    'pending',
    'checked_out',
    'regularized',
  ]

  return (
    <section className="history-panel" aria-labelledby="history-report-title">
      <div className="history-results-heading">
        <div>
          <h2 id="history-report-title">Estatísticas e exportação</h2>
          <p className="history-muted">
            Consideram todos os registros dos filtros aplicados, não apenas a
            página atual.
          </p>
        </div>
        <button
          className="secondary-button"
          type="button"
          disabled={loading}
          onClick={refresh}
        >
          Atualizar indicadores
        </button>
      </div>
      <div aria-busy={loading}>
        {loading ? (
          <p role="status">Calculando indicadores...</p>
        ) : error ? (
          <p role="alert" className="history-error">
            {error}
          </p>
        ) : (
          statistics && (
            <>
              <div className="history-report-totals" aria-label="Totais">
                <div>
                  <span>Presenças registradas</span>
                  <strong>{statistics.total_attendances}</strong>
                </div>
                <div>
                  <span>Crianças únicas</span>
                  <strong>{statistics.unique_children}</strong>
                </div>
                <div>
                  <span>Cultos com presenças</span>
                  <strong>{statistics.service_count}</strong>
                </div>
              </div>
              <div className="history-report-statuses" aria-label="Situações">
                {statuses.map((status) => (
                  <div
                    className={`history-report-status history-${status}`}
                    key={status}
                  >
                    <span>{HISTORY_STATUS_LABELS[status]}</span>
                    <strong>{statistics.status_counts[status]}</strong>
                  </div>
                ))}
              </div>
              <p className="history-muted">
                A idade é calculada na data do culto. Crianças únicas não são
                somadas entre grupos.
              </p>
              <div className="history-breakdowns">
                <Breakdown
                  title="Por mês"
                  firstColumn="Mês"
                  rows={statistics.by_month}
                />
                <Breakdown
                  title="Por culto"
                  firstColumn="Culto"
                  rows={statistics.by_service}
                />
                <Breakdown
                  title="Por sala"
                  firstColumn="Sala"
                  rows={statistics.by_room}
                />
                <Breakdown
                  title="Por idade no culto"
                  firstColumn="Idade"
                  rows={statistics.by_age}
                />
              </div>
            </>
          )
        )}
      </div>

      <div className="history-export-actions">
        <span className="history-muted">
          Exportar os registros detalhados dos filtros aplicados.
        </span>
        <button
          className="secondary-button"
          type="button"
          disabled={downloading !== null}
          onClick={() => void download('csv')}
        >
          {downloading === 'csv' ? 'Preparando CSV...' : 'Exportar CSV'}
        </button>
        <button
          className="login-button"
          type="button"
          disabled={downloading !== null}
          onClick={() => void download('xlsx')}
        >
          {downloading === 'xlsx' ? 'Preparando Excel...' : 'Exportar Excel'}
        </button>
      </div>
      {downloadError && (
        <p role="alert" className="history-error">
          {downloadError}
        </p>
      )}
    </section>
  )
}
