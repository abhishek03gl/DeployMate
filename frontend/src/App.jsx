import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  CheckCircle2,
  XCircle,
  Layers,
  RefreshCw,
  Server,
  ShieldCheck,
  Clock3,
  AlertCircle,
  Plus,
  Rocket,
  GitBranch,
  ExternalLink,
} from "lucide-react";

import "./App.css";

import { createDashboardRecovery, githubWorkflowUrl } from "./api";
import AuthBoundary from "./AuthBoundary";
import { sessionRequests } from "./auth";

const connectionLabels = {
  checking: ["Checking", "Checking backend connection."],
  waking: ["Connecting", "Backend may be waking up."],
  reconnecting: ["Reconnecting", "Reconnecting automatically."],
  connected: ["Connected", "FastAPI is responding successfully."],
  disconnected: ["Disconnected", "Backend connection could not be restored."],
};

function Dashboard({ session, onLogout, onSessionLoss }) {
  const [dashboard, setDashboard] = useState(null);
  const [health, setHealth] = useState(null);
  const [deployments, setDeployments] = useState([]);
  const [monitors, setMonitors] = useState([]);
  const [logs, setLogs] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [githubRuns, setGithubRuns] = useState([]);
  const [githubLoading, setGithubLoading] = useState(false);
  const [githubSyncing, setGithubSyncing] = useState(false);
  const [githubError, setGithubError] = useState("");
  const [alertLoading, setAlertLoading] = useState("");
  const [analysis, setAnalysis] = useState(null);
  const [analysisLoading, setAnalysisLoading] = useState("");
  const [analysisError, setAnalysisError] = useState("");
  const [logLevel, setLogLevel] = useState("ALL");
  const [logSearch, setLogSearch] = useState("");
  const [monitorLoading, setMonitorLoading] = useState("");
  const [addingMonitor, setAddingMonitor] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [formMessage, setFormMessage] = useState("");
  const [actionLoading, setActionLoading] = useState("");
  const [connectionState, setConnectionState] = useState("checking");
  const [retryInfo, setRetryInfo] = useState(null);
  const recovery = useRef(null);
  const githubRequest = useRef(null);
  const analysisRequest = useRef(null);
  const { read, request } = useMemo(() => sessionRequests({
    csrf: session.csrf_token,
    signal: session.signal,
    onLoss: onSessionLoss,
  }), [session, onSessionLoss]);
  const [formData, setFormData] = useState({
    project_name: "",
    environment: "Development",
    version: "v1.0.0",
  });

  const fetchGitHubWorkflowRuns = useCallback(async function () {
    if (!recovery.current) return;

    githubRequest.current?.abort();
    const controller = new AbortController();
    githubRequest.current = controller;
    try {
      setGithubLoading(true);
      setGithubError("");

      const data = await request(
        "/api/github/workflow-runs",
        { signal: controller.signal }
      );

      if (githubRequest.current === controller) {
        setGithubRuns((data.workflow_runs || []).map((run) => ({ ...run, url: githubWorkflowUrl(run.url) })));
      }
    } catch {
      if (githubRequest.current === controller) {
        setGithubError("Unable to retrieve GitHub workflow runs.");
      }
    } finally {
      if (githubRequest.current === controller) {
        githubRequest.current = null;
        setGithubLoading(false);
      }
    }
  }, [request]);

  async function handleGitHubSync() {
    try {
      setGithubSyncing(true);
      setGithubError("");

      const result = await request(
        "/api/github/sync",
        { method: "POST" }
      );

      await fetchGitHubWorkflowRuns();

      setFormMessage(
        `GitHub synchronization successful! ${result.synced_count} workflow runs retrieved.`
      );
    } catch (err) {
      setGithubError(err.message);
    } finally {
      setGithubSyncing(false);
    }
  }

  function refreshDashboard(options) {
    return recovery.current?.refresh(options);
  }

  useEffect(() => {
    const connection = createDashboardRecovery({
      request: read,
      onStart: () => {
        setLoading(true);
        setError("");
        setRetryInfo(null);
        setConnectionState((state) => state === "connected" ? state : "checking");
      },
      onAttempt: ({ attempt, maxAttempts }) => {
        if (attempt > 1) setRetryInfo({ attempt, maxAttempts });
      },
      onRetry: ({ attempt, maxAttempts, delay }) => {
        setConnectionState((state) =>
          state === "connected" || state === "reconnecting" ? "reconnecting" : "waking"
        );
        setRetryInfo({ attempt: attempt + 1, maxAttempts, delay });
      },
      onSuccess: (snapshot) => {
        setDashboard(snapshot.dashboard);
        setHealth(snapshot.health);
        setDeployments(snapshot.deployments.deployments || []);
        setMonitors(snapshot.monitors.monitors || []);
        setLogs(snapshot.logs.logs || []);
        setAlerts(snapshot.alerts.alerts || []);
        setConnectionState("connected");
        setRetryInfo(null);
        setLoading(false);
        // GitHub reads have their own lifecycle and do not block recovery.
        fetchGitHubWorkflowRuns();
      },
      onFailure: (failure) => {
        setConnectionState("disconnected");
        setRetryInfo(null);
        setLoading(false);
        setError(failure.status
          ? `The backend returned HTTP ${failure.status}. Check the backend before retrying.`
          : "Check that the backend is running and the API URL is correct, then retry.");
      },
    });
    recovery.current = connection;
    connection.refresh();

    return () => {
      recovery.current = null;
      connection.dispose();
      githubRequest.current?.abort();
      githubRequest.current = null;
      analysisRequest.current?.abort();
      analysisRequest.current = null;
    };
  }, [fetchGitHubWorkflowRuns, read]);

  function handleInputChange(event) {
    const { name, value } = event.target;

    setFormData((previous) => ({
      ...previous,
      [name]: value,
    }));
  }

  async function handleCreateDeployment(event) {
    event.preventDefault();

    try {
      setSubmitting(true);
      setFormMessage("");

      await request("/api/deployments", {
        method: "POST",
        body: formData,
      });

      setFormMessage("Deployment created successfully!");

      setFormData({
        project_name: "",
        environment: "Development",
        version: "v1.0.0",
      });

      setShowForm(false);
      await refreshDashboard({ afterMutation: true });
    } catch (err) {
      setFormMessage(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDeploymentAction(deploymentId, action, status = "") {
    try {
      setActionLoading(deploymentId);
      setFormMessage("");

      const url =
        action === "start"
          ? `/api/deployments/${deploymentId}/start`
          : `/api/deployments/${deploymentId}/complete`;

      const result = await request(url, {
        method: "POST",
        body: action === "start" ? undefined : { status },
      });

      setFormMessage(result.message);
      await refreshDashboard({ afterMutation: true });
    } catch (err) {
      setFormMessage(err.message);
    } finally {
      setActionLoading("");
    }
  }
  async function handleViewAnalysis(deploymentId) {
    analysisRequest.current?.abort();
    const controller = new AbortController();
    analysisRequest.current = controller;
    try {
      setAnalysisLoading(deploymentId);
      setAnalysisError("");
      setAnalysis(null);

      const result = await request(
        `/api/deployments/${deploymentId}/analysis`,
        { signal: controller.signal }
      );
      if (analysisRequest.current === controller) setAnalysis(result);
    } catch (err) {
      if (analysisRequest.current === controller && err.name !== "AbortError") setAnalysisError(err.message);
    } finally {
      if (analysisRequest.current === controller) {
        analysisRequest.current = null;
        setAnalysisLoading("");
      }
    }
  }
  async function handleMonitorCheck(monitorId) {
    try {
      setMonitorLoading(monitorId);
      setFormMessage("");

      const result = await request(
        `/api/monitors/${monitorId}/check`,
        { method: "POST" }
      );

      setFormMessage(
        `Health check completed: ${result.result.status} (${result.result.response_time_ms} ms)`
      );
      await refreshDashboard({ afterMutation: true });
    } catch (err) {
      setFormMessage(err.message);
    } finally {
      setMonitorLoading("");
    }
  }

  async function handleRegisterMonitor(event) {
    event.preventDefault();
    const form = event.currentTarget;
    setAddingMonitor(true);
    try {
      await request("/api/monitors", { method: "POST", body: Object.fromEntries(new FormData(form)) });
      form.reset();
      setFormMessage("Monitor registered successfully.");
      await refreshDashboard({ afterMutation: true });
    } catch (error) {
      if (error.name !== "AbortError") setFormMessage(error.message);
    } finally {
      setAddingMonitor(false);
    }
  }
  async function handleResolveAlert(alertId) {
    try {
      setAlertLoading(alertId);
      setFormMessage("");

      await request(
        `/api/alerts/${alertId}/resolve`,
        {
          method: "POST",
        }
      );

      setFormMessage("Alert resolved successfully!");
      await refreshDashboard({ afterMutation: true });
    } catch (err) {
      setFormMessage(err.message);
    } finally {
      setAlertLoading("");
    }
  }
  const stats = dashboard
    ? [
      {
        title: "Total Deployments",
        value: dashboard.total_deployments,
        icon: Layers,
        color: "blue",
      },
      {
        title: "Successful Deployments",
        value: dashboard.successful_deployments,
        icon: CheckCircle2,
        color: "green",
      },
      {
        title: "Failed Deployments",
        value: dashboard.failed_deployments,
        icon: XCircle,
        color: "red",
      },
      {
        title: "Success Rate",
        value: `${dashboard.success_rate}%`,
        icon: Activity,
        color: "purple",
      },
    ]
    : [];
  const infoCount = logs.filter(
    (log) => log.level === "INFO"
  ).length;

  const warningCount = logs.filter(
    (log) => log.level === "WARNING"
  ).length;

  const errorCount = logs.filter(
    (log) => log.level === "ERROR"
  ).length;
  function formatDate(dateString) {
    return new Date(dateString).toLocaleString();
  }

  function getStatusClass(status) {
    return status.toLowerCase().replace(/\s+/g, "-");
  }

  const [connectionBadge, connectionMessage] = connectionLabels[connectionState];
  const showingStaleData = dashboard && connectionState !== "connected";
  const healthIsCurrent = health && connectionState === "connected";

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-icon">
            <Activity size={23} />
          </div>
          <span>DeployMate</span>
        </div>

        <div className="nav-label">WORKSPACE</div>

        <nav>
          <a className="nav-item active" href="#overview">
            <Activity size={18} />
            Overview
          </a>
          <a className="nav-item" href="#deployments">
            <Layers size={18} />
            Deployments
          </a>
          <a className="nav-item" href="#services">
            <Server size={18} />
            Services
          </a>
          <a className="nav-item" href="#monitoring">
            <ShieldCheck size={18} />
            Monitoring
          </a>
          <a className="nav-item" href="#logs">
            <Activity size={18} />
            Logs
          </a>
          <a className="nav-item" href="#alerts">
            <AlertCircle size={18} />
            Alerts
          </a>
          <a className="nav-item" href="#github">
            <GitBranch size={18} />
            GitHub Actions
          </a>
        </nav>

        <div className="sidebar-bottom">
          <div className="owner-profile">
            <strong>{session.user.name}</strong>
            <span>{session.user.email}</span>
            <button type="button" className="refresh-button" onClick={onLogout}>Sign out</button>
          </div>
          <div className="sidebar-status">
            <span className="status-dot"></span>
            Monitoring workspace
          </div>
          <p>DeployMate v1.0</p>
        </div>
      </aside>

      <main className="main-content" id="overview">
        <header className="topbar">
          <div>
            <p className="breadcrumb">Workspace / Overview</p>
            <h1>Dashboard</h1>
            <p className="subtitle">
              Monitor your deployments and application health.
            </p>
          </div>

          <button
            className="refresh-button"
            onClick={() => refreshDashboard()}
            disabled={loading}
          >
            <RefreshCw size={16} className={loading ? "spin" : ""} />
            Refresh
          </button>
        </header>

        <section className={`connection-banner ${connectionState}`}>
          <div className="connection-info">
            <div className="connection-icon">
              <Server size={20} />
            </div>
            <div>
              <h3>Backend Connection</h3>
              <div role="status">
                <p>{connectionMessage}</p>
                {retryInfo && (
                  <span className="retry-progress">
                    Attempt {retryInfo.attempt} of {retryInfo.maxAttempts}
                    {retryInfo.delay ? ` starts in ${retryInfo.delay / 1000}s.` : " in progress."}
                  </span>
                )}
                {showingStaleData && <p>Showing last loaded data. It may be out of date.</p>}
              </div>
            </div>
          </div>

          <div className="connection-actions">
            <span className={`connection-badge ${connectionState}`} aria-hidden="true">
              <span className="status-dot"></span>
              {connectionBadge}
            </span>
            {connectionState === "disconnected" && (
              <button
                type="button"
                className="refresh-button connection-retry-button"
                onClick={() => refreshDashboard()}
              >
                <RefreshCw size={15} />
                Retry Connection
              </button>
            )}
          </div>
        </section>

        {error && (
          <div className="error-message">
            <AlertCircle size={18} />
            {error}
          </div>
        )}

        {formMessage && (
          <div className="form-message">
            {formMessage}
          </div>
        )}

        <section className="section">
          <div className="section-heading">
            <div>
              <h2>Deployment Overview</h2>
              <p>Your deployment statistics</p>
            </div>
            <span className="live-label">
              <span className="status-dot"></span>
              Auto-refresh: 15 sec
            </span>
          </div>

          <div className="stats-grid">
            {stats.map((stat) => {
              const Icon = stat.icon;

              return (
                <article className="stat-card" key={stat.title}>
                  <div className="stat-top">
                    <span>{stat.title}</span>
                    <div className={`stat-icon ${stat.color}`}>
                      <Icon size={20} />
                    </div>
                  </div>

                  <div className="stat-value">
                    {loading && !dashboard ? "..." : stat.value}
                  </div>

                  <p className="stat-description">
                    {stat.title === "Success Rate"
                      ? "Overall deployment success"
                      : "Recorded deployment count"}
                  </p>
                </article>
              );
            })}
          </div>
        </section>

        {/* Deployment History */}
        <section className="section deployment-section" id="deployments">
          <div className="section-heading">
            <div>
              <h2>Deployment History</h2>
              <p>View and manage your recent deployments</p>
            </div>

            <button
              className="create-button"
              onClick={() => {
                setFormMessage("");
                setShowForm(!showForm);
              }}
            >
              <Plus size={17} />
              Create Deployment
            </button>
          </div>

          {/* Create Deployment Form */}
          {showForm && (
            <form className="deployment-form" onSubmit={handleCreateDeployment}>
              <h3>
                <Rocket size={19} />
                New Deployment
              </h3>

              <div className="form-grid">
                <div className="form-field">
                  <label htmlFor="project_name">Project Name</label>
                  <input
                    id="project_name"
                    name="project_name"
                    value={formData.project_name}
                    onChange={handleInputChange}
                    placeholder="Enter project name"
                    minLength={2}
                    maxLength={100}
                    required
                  />
                </div>

                <div className="form-field">
                  <label htmlFor="environment">Environment</label>
                  <select
                    id="environment"
                    name="environment"
                    value={formData.environment}
                    onChange={handleInputChange}
                  >
                    <option value="Development">Development</option>
                    <option value="Staging">Staging</option>
                    <option value="Production">Production</option>
                  </select>
                </div>

                <div className="form-field">
                  <label htmlFor="version">Version</label>
                  <input
                    id="version"
                    name="version"
                    value={formData.version}
                    onChange={handleInputChange}
                    placeholder="e.g. v1.0.0"
                    maxLength={30}
                    required
                  />
                </div>
              </div>

              <div className="form-actions">
                <button
                  type="button"
                  className="cancel-button"
                  onClick={() => setShowForm(false)}
                >
                  Cancel
                </button>

                <button
                  type="submit"
                  className="create-button"
                  disabled={submitting}
                >
                  {submitting ? "Creating..." : "Create Deployment"}
                </button>
              </div>
            </form>
          )}

          <div className="deployment-table-wrapper">
            <table className="deployment-table">

              <thead>
                <tr>
                  <th>Project</th>
                  <th>Environment</th>
                  <th>Version</th>
                  <th>Status</th>
                  <th>Created At</th>
                  <th>Started At</th>
                  <th>Completed At</th>
                  <th>Actions</th>
                </tr>
              </thead>


              <tbody>
                {deployments.length > 0 ? (
                  deployments.map((deployment) => (

                    <tr key={deployment.id}>
                      <td>
                        <strong>{deployment.project_name}</strong>
                        <small className="deployment-id">
                          ID: {deployment.id}
                        </small>
                      </td>

                      <td>{deployment.environment}</td>
                      <td>{deployment.version}</td>

                      <td>
                        <span
                          className={`deployment-status ${getStatusClass(
                            deployment.status
                          )}`}
                        >
                          {deployment.status}
                        </span>
                      </td>

                      <td>{formatDate(deployment.created_at)}</td>

                      <td>
                        {deployment.started_at
                          ? formatDate(deployment.started_at)
                          : "—"}
                      </td>

                      <td>
                        {deployment.completed_at
                          ? formatDate(deployment.completed_at)
                          : "—"}
                      </td>

                      <td>
                        <div className="deployment-actions">
                          {deployment.status === "Queued" && (
                            <button
                              className="action-button start-action"
                              disabled={actionLoading === deployment.id}
                              onClick={() =>
                                handleDeploymentAction(deployment.id, "start")
                              }
                            >
                              {actionLoading === deployment.id
                                ? "Processing..."
                                : "Start"}
                            </button>
                          )}

                          {deployment.status === "Running" && (
                            <>
                              <button
                                className="action-button success-action"
                                disabled={actionLoading === deployment.id}
                                onClick={() =>
                                  handleDeploymentAction(
                                    deployment.id,
                                    "complete",
                                    "Success"
                                  )
                                }
                              >
                                Simulate Success
                              </button>

                              <button
                                className="action-button failure-action"
                                disabled={actionLoading === deployment.id}
                                onClick={() =>
                                  handleDeploymentAction(
                                    deployment.id,
                                    "complete",
                                    "Failed"
                                  )
                                }
                              >
                                Simulate Failure
                              </button>
                            </>
                          )}

                          {deployment.status === "Success" && (
                            <span className="completed-label">
                              Completed
                            </span>
                          )}

                          {deployment.status === "Failed" && (
                            <>
                              <span className="completed-label">
                                Failed
                              </span>

                              <button
                                className="action-button failure-action"
                                disabled={analysisLoading === deployment.id}
                                onClick={() => handleViewAnalysis(deployment.id)}
                              >
                                {analysisLoading === deployment.id
                                  ? "Analyzing..."
                                  : "View Analysis"}
                              </button>
                            </>
                          )}
                        </div>
                      </td>
                    </tr>

                  ))
                ) : (
                  <tr>
                    <td colSpan="8" className="empty-state">
                      {loading
                        ? "Loading deployments..."
                        : "No deployments found. Create your first deployment!"}
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
                    {/* Stage 10: Deployment Failure Analysis */}
          {analysisError && (
            <div className="error-message">
              <AlertCircle size={18} />
              {analysisError}
            </div>
          )}

          {analysis && (
            <div className="panel failure-analysis-panel">
              <div className="panel-heading">
                <div>
                  <h2>Deployment Failure Analysis</h2>
                  <p>
                    Diagnosis for {analysis.project_name}
                  </p>
                </div>

                <AlertCircle size={24} />
              </div>

              <div className="stats-grid">
                <article className="stat-card">
                  <div className="stat-top">
                    <span>Environment</span>
                  </div>
                  <div className="stat-value">
                    {analysis.environment}
                  </div>
                </article>

                <article className="stat-card">
                  <div className="stat-top">
                    <span>Severity</span>
                  </div>
                  <div className="stat-value">
                    {analysis.severity}
                  </div>
                </article>

                <article className="stat-card">
                  <div className="stat-top">
                    <span>Analysis Type</span>
                  </div>
                  <div className="stat-value">
                    {analysis.analysis_type}
                  </div>
                </article>
              </div>

              <div className="health-details">
                <div>
                  <span>Failure Reason</span>
                  <strong>{analysis.failure_reason}</strong>
                </div>

                <div>
                  <span>Identified Root Cause</span>
                  <strong>{analysis.root_cause}</strong>
                </div>

                <div>
                  <span>Recommended Solution</span>
                  <strong>{analysis.recommendation}</strong>
                </div>
              </div>

              <button
                className="refresh-button"
                onClick={() => setAnalysis(null)}
              >
                Close Analysis
              </button>
            </div>
          )}
        </section>


        {/* Stage 5: Application Health Monitoring */}

        {/* Stage 9: GitHub Actions Monitoring */}
        <section className="section" id="github">
          <div className="section-heading">
            <div>
              <h2>GitHub Actions Monitoring</h2>
              <p>Track CI pipeline executions from your GitHub repository</p>
            </div>

            <button
              className="refresh-button"
              onClick={handleGitHubSync}
              disabled={githubSyncing}
            >
              <RefreshCw
                size={16}
                className={githubSyncing ? "spin" : ""}
              />
              {githubSyncing ? "Syncing..." : "Sync GitHub"}
            </button>
          </div>

          {githubError && (
            <div className="error-message">
              <AlertCircle size={18} />
              {githubError}
            </div>
          )}

          <div className="stats-grid">
            <article className="stat-card">
              <div className="stat-top">
                <span>Total Workflow Runs</span>
                <GitBranch size={20} />
              </div>
              <div className="stat-value">{githubRuns.length}</div>
              <p className="stat-description">Retrieved from GitHub</p>
            </article>

            <article className="stat-card">
              <div className="stat-top">
                <span>Successful Runs</span>
                <CheckCircle2 size={20} />
              </div>
              <div className="stat-value">
                {githubRuns.filter(
                  (run) => run.conclusion === "success"
                ).length}
              </div>
              <p className="stat-description">Completed successfully</p>
            </article>

            <article className="stat-card">
              <div className="stat-top">
                <span>Failed Runs</span>
                <XCircle size={20} />
              </div>
              <div className="stat-value">
                {githubRuns.filter(
                  (run) =>
                    run.conclusion === "failure" ||
                    run.conclusion === "timed_out"
                ).length}
              </div>
              <p className="stat-description">Unsuccessful executions</p>
            </article>
          </div>

          <div className="panel">
            <div className="deployment-table-wrapper">
              <table className="deployment-table">
                <thead>
                  <tr>
                    <th>Workflow</th>
                    <th>Run</th>
                    <th>Branch</th>
                    <th>Event</th>
                    <th>Status</th>
                    <th>Created At</th>
                    <th>GitHub</th>
                  </tr>
                </thead>

                <tbody>
                  {githubRuns.length > 0 ? (
                    githubRuns.map((run) => (
                      <tr key={run.id}>
                        <td>
                          <strong>{run.name}</strong>
                        </td>

                        <td>#{run.run_number}</td>

                        <td>{run.branch || "—"}</td>

                        <td>{run.event || "—"}</td>

                        <td>
                          <span
                            className={`deployment-status ${run.status === "completed"
                              ? run.conclusion === "success"
                                ? "success"
                                : run.conclusion === "failure" ||
                                  run.conclusion === "timed_out"
                                  ? "failed"
                                  : "running"
                              : "running"
                              }`}
                          >
                            {run.status === "completed"
                              ? run.conclusion || "Completed"
                              : run.status}
                          </span>
                        </td>

                        <td>
                          {run.created_at
                            ? formatDate(run.created_at)
                            : "—"}
                        </td>

                        <td>
                          {run.url ? (
                            <a
                              href={run.url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="action-button start-action"
                            >
                              View Run <ExternalLink size={14} />
                            </a>
                          ) : (
                            "—"
                          )}
                        </td>
                      </tr>
                    ))
                  ) : (
                    <tr>
                      <td colSpan="7" className="empty-state">
                        {githubLoading
                          ? "Loading GitHub workflow runs..."
                          : "No workflow runs found. Click Sync GitHub to retrieve them."}
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>

            <p className="stat-description">
              Repository: abhishek03gl/DeployMate ·
              Stored in PostgreSQL
            </p>
          </div>
        </section>

        <section className="section" id="monitoring">
          <div className="section-heading">
            <div>
              <h2>Application Health Monitoring</h2>
              <p>Live availability and response-time checks for registered applications</p>
            </div>
            <button className="refresh-button" onClick={() => refreshDashboard()}>
              <RefreshCw size={16} />
              Refresh monitors
            </button>
          </div>
          <form className="monitor-registration panel" onSubmit={handleRegisterMonitor}>
            <label>Monitor name <input name="name" minLength={2} maxLength={100} required /></label>
            <label>Approved service URL <input name="url" type="url" maxLength={500} required /></label>
            <button className="refresh-button" type="submit" disabled={addingMonitor}>
              {addingMonitor ? "Registering…" : "Register monitor"}
            </button>
          </form>

          {monitors.length > 0 ? (
            <div className="stats-grid">
              {monitors.map((monitor) => (
                <article className="stat-card" key={monitor.id}>
                  <div className="stat-top">
                    <span>{monitor.name}</span>
                    <span className={`connection-badge ${monitor.status === "Online"
                      ? "online"
                      : monitor.status === "Offline"
                        ? "offline"
                        : ""
                      }`}>
                      <span className="status-dot"></span>
                      {monitor.status}
                    </span>
                  </div>

                  <p className="stat-description" style={{ overflowWrap: "anywhere" }}>
                    {monitor.url}
                  </p>

                  <div className="stat-value">
                    {monitor.response_time_ms !== null
                      ? `${monitor.response_time_ms} ms`
                      : "Not checked"}
                  </div>

                  <p className="stat-description">
                    HTTP status: {monitor.status_code ?? "—"}
                  </p>

                  <p className="stat-description">
                    Last checked: {monitor.last_checked
                      ? formatDate(monitor.last_checked)
                      : "Never"}
                  </p>

                  <button
                    className="refresh-button"
                    onClick={() => handleMonitorCheck(monitor.id)}
                    disabled={monitorLoading === monitor.id}
                  >
                    <Activity size={16} />
                    {monitorLoading === monitor.id ? "Checking..." : "Check now"}
                  </button>
                </article>
              ))}
            </div>
          ) : (
            <article className="panel">
              <p>No applications are registered for monitoring yet.</p>
              <p>Register an approved destination to begin monitoring it.</p>
            </article>
          )}
        </section>

        {/* Stage 6: Live Log Management */}
        {/* Stage 6: Live Log Management */}
        <section className="section" id="logs">
          <div className="section-heading">
            <div>
              <h2>Live Application Logs</h2>
              <p>Monitor application events, warnings and errors</p>
            </div>

            <button className="refresh-button" onClick={() => refreshDashboard()}>
              <RefreshCw size={16} />
              Refresh logs
            </button>
          </div>

          {/* Automatic Error Detection */}
          {errorCount > 0 && (
            <div className="error-message">
              <AlertCircle size={20} />
              <div>
                <strong>Application Errors Detected!</strong>
                <p>
                  DeployMate has detected {errorCount} ERROR log(s).
                  Please investigate the application logs.
                </p>
              </div>
            </div>
          )}

          {/* Log Severity Counters */}
          <div className="stats-grid">
            <article className="stat-card">
              <div className="stat-top">
                <span>INFO Logs</span>
                <Activity size={20} />
              </div>
              <div className="stat-value">{infoCount}</div>
              <p className="stat-description">Normal application events</p>
            </article>

            <article className="stat-card">
              <div className="stat-top">
                <span>WARNING Logs</span>
                <AlertCircle size={20} />
              </div>
              <div className="stat-value">{warningCount}</div>
              <p className="stat-description">Events requiring attention</p>
            </article>

            <article className="stat-card">
              <div className="stat-top">
                <span>ERROR Logs</span>
                <XCircle size={20} />
              </div>
              <div className="stat-value">{errorCount}</div>
              <p className="stat-description">Application failures detected</p>
            </article>
          </div>

          {/* Log Filters and Table */}
          <div className="panel">
            <div className="form-grid">
              <div className="form-field">
                <label htmlFor="logLevel">Filter by severity</label>
                <select
                  id="logLevel"
                  value={logLevel}
                  onChange={(event) => setLogLevel(event.target.value)}
                >
                  <option value="ALL">All Levels</option>
                  <option value="INFO">INFO</option>
                  <option value="WARNING">WARNING</option>
                  <option value="ERROR">ERROR</option>
                </select>
              </div>

              <div className="form-field">
                <label htmlFor="logSearch">Search logs</label>
                <input
                  id="logSearch"
                  type="text"
                  placeholder="Search log messages..."
                  value={logSearch}
                  onChange={(event) => setLogSearch(event.target.value)}
                />
              </div>
            </div>

            <div className="deployment-table-wrapper">
              <table className="deployment-table">
                <thead>
                  <tr>
                    <th>Timestamp</th>
                    <th>Application</th>
                    <th>Severity</th>
                    <th>Message</th>
                  </tr>
                </thead>

                <tbody>
                  {logs
                    .filter((log) =>
                      logLevel === "ALL" || log.level === logLevel
                    )
                    .filter((log) =>
                      log.message.toLowerCase().includes(logSearch.toLowerCase())
                    )
                    .map((log) => (
                      <tr key={log.id}>
                        <td>{formatDate(log.timestamp)}</td>
                        <td>{log.application}</td>
                        <td>
                          <span className={`deployment-status ${log.level.toLowerCase()}`}>
                            {log.level}
                          </span>
                        </td>
                        <td>{log.message}</td>
                      </tr>
                    ))}

                  {logs.filter((log) =>
                    (logLevel === "ALL" || log.level === logLevel) &&
                    log.message.toLowerCase().includes(logSearch.toLowerCase())
                  ).length === 0 && (
                      <tr>
                        <td colSpan="4" className="empty-state">
                          No matching logs found.
                        </td>
                      </tr>
                    )}
                </tbody>
              </table>
            </div>

            <p className="stat-description">
              Total logs: {logs.length} · Auto-refresh: 15 seconds
            </p>
          </div>
        </section>
        {/* Stage 7: Alert Management */}
        <section className="section" id="alerts">
          <div className="section-heading">
            <div>
              <h2>Alert Management</h2>
              <p>Track deployment failures and application downtime</p>
            </div>

            <button className="refresh-button" onClick={() => refreshDashboard()}>
              <RefreshCw size={16} />
              Refresh alerts
            </button>
          </div>

          {/* Alert Statistics */}
          <div className="stats-grid">
            <article className="stat-card">
              <div className="stat-top">
                <span>Total Alerts</span>
                <AlertCircle size={20} />
              </div>
              <div className="stat-value">{alerts.length}</div>
              <p className="stat-description">All recorded alerts</p>
            </article>

            <article className="stat-card">
              <div className="stat-top">
                <span>Active Alerts</span>
                <XCircle size={20} />
              </div>
              <div className="stat-value">
                {alerts.filter((alert) => alert.status === "Active").length}
              </div>
              <p className="stat-description">Require attention</p>
            </article>

            <article className="stat-card">
              <div className="stat-top">
                <span>Resolved Alerts</span>
                <CheckCircle2 size={20} />
              </div>
              <div className="stat-value">
                {alerts.filter((alert) => alert.status === "Resolved").length}
              </div>
              <p className="stat-description">Successfully resolved</p>
            </article>
          </div>

          {/* Alerts Table */}
          <div className="panel">
            <div className="deployment-table-wrapper">
              <table className="deployment-table">
                <thead>
                  <tr>
                    <th>Alert</th>
                    <th>Severity</th>
                    <th>Source</th>
                    <th>Status</th>
                    <th>Created At</th>
                    <th>Actions</th>
                  </tr>
                </thead>

                <tbody>
                  {alerts.length > 0 ? (
                    alerts.map((alert) => (
                      <tr key={alert.id}>
                        <td>
                          <strong>{alert.title}</strong>
                          <small className="deployment-id">
                            {alert.message}
                          </small>
                        </td>

                        <td>
                          <span className="deployment-status failed">
                            {alert.severity}
                          </span>
                        </td>

                        <td>{alert.source}</td>

                        <td>
                          <span
                            className={`deployment-status ${alert.status === "Active" ? "running" : "success"
                              }`}
                          >
                            {alert.status}
                          </span>
                        </td>

                        <td>{formatDate(alert.created_at)}</td>

                        <td>
                          {alert.status === "Active" ? (
                            <button
                              className="action-button success-action"
                              disabled={alertLoading === alert.id}
                              onClick={() => handleResolveAlert(alert.id)}
                            >
                              {alertLoading === alert.id
                                ? "Resolving..."
                                : "Resolve"}
                            </button>
                          ) : (
                            <span className="completed-label">
                              Resolved
                            </span>
                          )}
                        </td>
                      </tr>
                    ))
                  ) : (
                    <tr>
                      <td colSpan="6" className="empty-state">
                        No alerts found. Your applications are being monitored.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>

            <p className="stat-description">
              Total alerts: {alerts.length} · Auto-refresh: 15 seconds
            </p>
          </div>
        </section>
        <section className="content-grid">
          <article className="panel" id="services">
            <div className="panel-heading">
              <div>
                <h2>System Health</h2>
                <p>Backend application status</p>
              </div>
              <ShieldCheck size={21} />
            </div>

            <div className="health-content">
              <div className={`health-symbol ${healthIsCurrent ? "healthy" : "unhealthy"}`}>
                {healthIsCurrent ? (
                  <CheckCircle2 size={32} />
                ) : (
                  <AlertCircle size={32} />
                )}
              </div>
              <h3>{health?.status || "Waiting for connection"}</h3>
              <p>{health?.application || "DeployMate"} API</p>
            </div>

            <div className="health-details">
              <div>
                <span>Application</span>
                <strong>{health?.application || "DeployMate"}</strong>
              </div>
              <div>
                <span>{health && !healthIsCurrent ? "Last known API status" : "API Status"}</span>
                <strong>{health?.status || "Unknown"}</strong>
              </div>
            </div>
          </article>

          <article className="panel" id="monitoring-activity">
            <div className="panel-heading">
              <div>
                <h2>Monitoring Activity</h2>
                <p>Dashboard data updates</p>
              </div>
              <Clock3 size={21} />
            </div>

            <div className="activity-item">
              <span className="activity-icon green">
                <CheckCircle2 size={18} />
              </span>
              <div>
                <strong>Dashboard API</strong>
                <p>Statistics retrieved from FastAPI</p>
              </div>
              <span className="activity-status">Active</span>
            </div>

            <div className="activity-item">
              <span className="activity-icon blue">
                <RefreshCw size={18} />
              </span>
              <div>
                <strong>Automatic refresh</strong>
                <p>{connectionState === "disconnected"
                  ? "Use Retry Connection to resume dashboard checks"
                  : "Dashboard checks every 15 seconds while connected"}</p>
              </div>
              <span className="activity-status">
                {connectionState === "disconnected" ? "Paused" : connectionBadge}
              </span>
            </div>

            <div className="activity-item">
              <span className="activity-icon purple">
                <Server size={18} />
              </span>
              <div>
                <strong>Health endpoint</strong>
                <p>Application health check</p>
              </div>
              <span className="activity-status">Active</span>
            </div>
          </article>
        </section>

        <footer className="footer">
          DeployMate © 2026 · Intelligent Deployment Monitoring Platform
        </footer>
      </main>
    </div>
  );
}

export default function App() {
  return <AuthBoundary Dashboard={Dashboard} />;
}
