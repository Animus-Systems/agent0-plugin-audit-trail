import { createStore } from "/js/AlpineStore.js";
import { getContext } from "/index.js";
import * as API from "/js/api.js";
import { openModal } from "/js/modals.js";
import { toastFrontendError } from "/components/notifications/notification-store.js";

const AUDIT_API = "/plugins/ciq_audit_trail/audit_api";
const TITLE = "Audit Trail";

function normalizeError(error) {
  return error instanceof Error ? error.message : String(error);
}

export const store = createStore("auditTrail", {
  contextId: "",
  projectName: "",
  loading: false,
  detailLoading: false,
  exporting: false,
  tickets: [],
  selectedTicketId: "",
  ticketDetail: null,
  costPeriod: "daily",
  summary: {
    total_tasks: 0,
    total_cost_usd: 0,
    avg_duration_s: 0,
    daily_costs: [],
    weekly_costs: [],
    monthly_costs: [],
  },
  filters: {
    query: "",
    status: "",
    agent_profile: "",
    tag: "",
  },

  async openModal() {
    await openModal("/plugins/ciq_audit_trail/webui/main.html");
  },

  async onOpen() {
    this.contextId = getContext?.() || "";
    await this.refresh();
  },

  cleanup() {
    this.detailLoading = false;
  },

  async refresh() {
    await Promise.all([this.loadSummary(), this.loadTickets()]);
  },

  async loadSummary() {
    try {
      const response = await API.callJsonApi(AUDIT_API, {
        action: "get_summary",
        context: this.contextId,
      });
      if (response.success) {
        if (response.project_name) this.projectName = response.project_name;
        this.summary = {
          total_tasks: response.total_tasks || 0,
          total_cost_usd: response.total_cost_usd || 0,
          avg_duration_s: response.avg_duration_s || 0,
          daily_costs: response.daily_costs || [],
          weekly_costs: response.weekly_costs || [],
          monthly_costs: response.monthly_costs || [],
        };
      }
    } catch (error) {
      void toastFrontendError(`Failed to load summary: ${normalizeError(error)}`, TITLE);
    }
  },

  async loadTickets() {
    this.loading = true;
    try {
      const response = await API.callJsonApi(AUDIT_API, {
        action: "list_tickets",
        context: this.contextId,
        filters: this.filters,
        limit: 200,
        offset: 0,
      });
      if (response.success) {
        this.tickets = response.tickets || [];
        if (this.selectedTicketId) {
          const stillExists = this.tickets.some((ticket) => ticket.id === this.selectedTicketId);
          if (!stillExists) {
            this.selectedTicketId = "";
            this.ticketDetail = null;
          }
        }
      }
    } catch (error) {
      void toastFrontendError(`Failed to load tickets: ${normalizeError(error)}`, TITLE);
    } finally {
      this.loading = false;
    }
  },

  async openTicket(ticketId) {
    this.selectedTicketId = ticketId;
    this.detailLoading = true;
    try {
      const response = await API.callJsonApi(AUDIT_API, {
        action: "get_ticket",
        context: this.contextId,
        ticket_id: ticketId,
      });
      if (response.success) {
        this.ticketDetail = response.ticket;
      }
    } catch (error) {
      void toastFrontendError(`Failed to load ticket detail: ${normalizeError(error)}`, TITLE);
    } finally {
      this.detailLoading = false;
    }
  },

  async exportTickets(format) {
    this.exporting = true;
    try {
      const response = await fetch(AUDIT_API, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": API.getCsrfToken?.() || "",
        },
        body: JSON.stringify({
          action: "export",
          context: this.contextId,
          format,
        }),
      });
      if (!response.ok) {
        throw new Error(await response.text());
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `audit-trail.${format === "json" ? "json" : "csv"}`;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (error) {
      void toastFrontendError(`Failed to export tickets: ${normalizeError(error)}`, TITLE);
    } finally {
      this.exporting = false;
    }
  },

  async deleteSelected() {
    if (!this.ticketDetail?.id) {
      return;
    }
    try {
      const response = await API.callJsonApi(AUDIT_API, {
        action: "delete_ticket",
        context: this.contextId,
        ticket_id: this.ticketDetail.id,
      });
      if (response.success) {
        this.selectedTicketId = "";
        this.ticketDetail = null;
        await this.refresh();
      }
    } catch (error) {
      void toastFrontendError(`Failed to delete ticket: ${normalizeError(error)}`, TITLE);
    }
  },

  resetFilters() {
    this.filters = {
      query: "",
      status: "",
      agent_profile: "",
      tag: "",
    };
    void this.loadTickets();
  },

  activeCostData() {
    if (this.costPeriod === "weekly") return this.summary.weekly_costs || [];
    if (this.costPeriod === "monthly") return this.summary.monthly_costs || [];
    return this.summary.daily_costs || [];
  },

  chartRows() {
    const rows = Array.isArray(this.activeCostData()) ? this.activeCostData() : [];
    const limit = this.costPeriod === "monthly" ? 24 : this.costPeriod === "weekly" ? 26 : 30;
    const max = rows.reduce((acc, item) => Math.max(acc, Number(item.total_cost_usd || 0)), 0) || 1;
    return rows.slice(0, limit).map((item) => ({
      ...item,
      label: item.period || item.day || "",
      percent: Math.max(4, Math.round((Number(item.total_cost_usd || 0) / max) * 100)),
    }));
  },

  setCostPeriod(period) {
    this.costPeriod = period;
  },

  parsedToolCalls() {
    if (!this.ticketDetail?.tool_calls) {
      return [];
    }
    try {
      return JSON.parse(this.ticketDetail.tool_calls);
    } catch {
      return [];
    }
  },

  formatToolCall(toolCall) {
    return JSON.stringify(toolCall.kvps || {}, null, 2);
  },

  formatTimestamp(timestamp) {
    if (!timestamp) {
      return "n/a";
    }
    try {
      return new Date(timestamp * 1000).toLocaleString();
    } catch {
      return "n/a";
    }
  },

  formatCost(cost) {
    if (cost === null || cost === undefined || Number.isNaN(Number(cost))) {
      return "n/a";
    }
    return `$${Number(cost).toFixed(4)}`;
  },

  formatDuration(duration) {
    if (duration === null || duration === undefined || Number.isNaN(Number(duration))) {
      return "n/a";
    }
    const seconds = Number(duration);
    if (seconds < 60) {
      return `${seconds.toFixed(1)}s`;
    }
    return `${(seconds / 60).toFixed(1)}m`;
  },

  formatTags(rawTags) {
    if (!rawTags) {
      return "none";
    }
    try {
      const tags = JSON.parse(rawTags);
      return Array.isArray(tags) && tags.length > 0 ? tags.join(", ") : "none";
    } catch {
      return "none";
    }
  },

  statusClass(status) {
    return `audit-status-${String(status || "").toLowerCase()}`;
  },
});
