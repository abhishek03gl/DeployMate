import { useEffect, useState } from "react";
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

const API_URL = import.meta.env.VITE_API_URL || "http://127.0.0.1:8000";

function App() {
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
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [formMessage, setFormMessage] = useState("");
  const [actionLoading, setActionLoading] = useState("");
  const [formData, setFormData] = useState({
    project_name: "",
    environment: "Development",
    version: "v1.0.0",
  });

  async function fetchGitHubWorkflowRuns() {
    try {
      setGithubLoading(true);
      setGithubError("");

      const response = await fetch(
        `${API_URL}/api/github/workflow-runs`
      );

      if (!response.ok) {
        throw new Error("Unable to retrieve GitHub workflow runs.");
      }

      const data = await response.json();
      setGithubRuns(data.workflow_runs || []);
    } catch (err) {
      setGithubError(err.message);
    } finally {
      setGithubLoading(false);
    }
  }

  async function handleGitHubSync() {
    try {
      setGithubSyncing(true);
      setGithubError("");

      const response = await fetch(
        `${API_URL}/api/github/sync`,
        { method: "POST" }
      );

      const result = await response.json();

      if (!response.ok) {
        throw new Error(
          result.detail || "GitHub synchronization failed."
        );
      }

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

  async function fetchDashboard() {
    async function fetchGitHubWorkflowRuns() {
      try {
        setGithubLoading(true);
        setGithubError("");

        const response = await fetch(
          `${API_URL}/api/github/workflow-runs`
        );

        if (!response.ok) {
          throw new Error("Unable to retrieve GitHub workflow runs.");
        }

        const data = await response.json();
        setGithubRuns(data.workflow_runs || []);
      } catch (err) {
        setGithubError(err.message);
      } finally {
        setGithubLoading(false);
      }
    }

    async function handleGitHubSync() {
      try {
        setGithubSyncing(true);
        setGithubError("");

        const response = await fetch(
          `${API_URL}/api/github/sync`,
          { method: "POST" }
        );

        const result = await response.json();

        if (!response.ok) {
          throw new Error(result.detail || "GitHub synchronization failed.");
        }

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
    try {
      setError("");
      const [
        dashboardResponse,
        healthResponse,
        deploymentResponse,
        monitorResponse,
        logsResponse,
        alertsResponse,
      ] = await Promise.all([
        fetch(`${API_URL}/api/dashboard`),
        fetch(`${API_URL}/api/health`),
        fetch(`${API_URL}/api/deployments`),
        fetch(`${API_URL}/api/monitors`),
        fetch(`${API_URL}/api/logs`),
        fetch(`${API_URL}/api/alerts`),
      ]);

      if (
        !dashboardResponse.ok ||
        !healthResponse.ok ||
        !deploymentResponse.ok ||
        !monitorResponse.ok ||
        !logsResponse.ok ||
        !alertsResponse.ok
      ) {
        throw new Error("Backend returned an unsuccessful response.");
      }

      const dashboardData = await dashboardResponse.json();
      const healthData = await healthResponse.json();
      const deploymentData = await deploymentResponse.json();
      const monitorData = await monitorResponse.json();
      const logsData = await logsResponse.json();
      const alertsData = await alertsResponse.json();

      setDashboard(dashboardData);
      setHealth(healthData);
      setDeployments(deploymentData.deployments || []);
      setMonitors(monitorData.monitors || []);
      setLogs(logsData.logs || []);
      setAlerts(alertsData.alerts || []);
      await fetchGitHubWorkflowRuns();
    } catch (err) {
      setError(
        "Unable to connect to the backend. Make sure FastAPI is running on port 8000."
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    fetchDashboard();

    const interval = setInterval(fetchDashboard, 15000);

    return () => clearInterval(interval);
  }, []);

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

      const response = await fetch(`${API_URL}/api/deployments`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(formData),
      });

      const result = await response.json();

      if (!response.ok) {
        throw new Error(
          result.detail
            ? JSON.stringify(result.detail)
            : "Unable to create deployment."
        );
      }

      setFormMessage("Deployment created successfully!");

      setFormData({
        project_name: "",
        environment: "Development",
        version: "v1.0.0",
      });

      setShowForm(false);
      await fetchDashboard();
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
          ? `${API_URL}/api/deployments/${deploymentId}/start`
          : `${API_URL}/api/deployments/${deploymentId}/complete`;

      const response = await fetch(url, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        ...(action === "start"
          ? {}
          : {
            body: JSON.stringify({ status }),
          }),
      });

      const result = await response.json();

      if (!response.ok) {
        throw new Error(result.detail || "Deployment action failed.");
      }

      setFormMessage(result.message);
      await fetchDashboard();
    } catch (err) {
      setFormMessage(err.message);
    } finally {
      setActionLoading("");
    }
  }
  async function handleViewAnalysis(deploymentId) {
    try {
      setAnalysisLoading(deploymentId);
      setAnalysisError("");
      setAnalysis(null);

      const response = await fetch(
        `${API_URL}/api/deployments/${deploymentId}/analysis`
      );

      const result = await response.json();

      if (!response.ok) {
        throw new Error(
          result.detail || "Unable to retrieve failure analysis."
        );
      }

      setAnalysis(result);
    } catch (err) {
      setAnalysisError(err.message);
    } finally {
      setAnalysisLoading("");
    }
  }
  async function handleMonitorCheck(monitorId) {
    try {
      setMonitorLoading(monitorId);
      setFormMessage("");

      const response = await fetch(
        `${API_URL}/api/monitors/${monitorId}/check`,
        { method: "POST" }
      );

      const result = await response.json();

      if (!response.ok) {
        throw new Error(result.detail || "Health check failed.");
      }

      setFormMessage(
        `Health check completed: ${result.result.status} (${result.result.response_time_ms} ms)`
      );
      await fetchDashboard();
    } catch (err) {
      setFormMessage(err.message);
    } finally {
      setMonitorLoading("");
    }
  }
  async function handleResolveAlert(alertId) {
    try {
      setAlertLoading(alertId);
      setFormMessage("");

      const response = await fetch(
        `${API_URL}/api/alerts/${alertId}/resolve`,
        {
          method: "POST",
        }
      );

      const result = await response.json();

      if (!response.ok) {
        throw new Error(result.detail || "Unable to resolve alert.");
      }

      setFormMessage("Alert resolved successfully!");
      await fetchDashboard();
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
            onClick={fetchDashboard}
            disabled={loading}
          >
            <RefreshCw size={16} className={loading ? "spin" : ""} />
            Refresh
          </button>
        </header>

        <section className="connection-banner">
          <div className="connection-info">
            <div className="connection-icon">
              <Server size={20} />
            </div>
            <div>
              <h3>Backend Connection</h3>
              <p>
                {health
                  ? "FastAPI is responding successfully."
                  : "Checking backend connection..."}
              </p>
            </div>
          </div>

          <span className={`connection-badge ${health ? "online" : "offline"}`}>
            <span className="status-dot"></span>
            {health ? "Connected" : loading ? "Checking" : "Disconnected"}
          </span>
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
            <button className="refresh-button" onClick={fetchDashboard}>
              <RefreshCw size={16} />
              Refresh monitors
            </button>
          </div>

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
              <p>Register one using POST /api/monitors in the FastAPI Swagger page.</p>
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

            <button className="refresh-button" onClick={fetchDashboard}>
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

            <button className="refresh-button" onClick={fetchDashboard}>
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
              <div className={`health-symbol ${health ? "healthy" : "unhealthy"}`}>
                {health ? (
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
                <span>API Status</span>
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
                <p>Dashboard checks every 15 seconds</p>
              </div>
              <span className="activity-status">Active</span>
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

export default App;
