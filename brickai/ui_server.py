"""Local Web UI Control Plane server and zero-AI-slop HTML renderer."""

from __future__ import annotations

import html
import json
import threading
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from brickai import __version__
from brickai.core.checkpoint import list_checkpoints, save_checkpoint
from brickai.core.health import doctor_report
from brickai.core.memory import VALID_KINDS, memory_query
from brickai.core.paths import repo_root
from brickai.core.policy_guard import PolicyViolation

MAX_POST_BODY_BYTES = 1_048_576

I18N: dict[str, dict[str, str]] = {
    "en": {
        "page.title": "BrickAITools v{version} — Control Plane",
        "brand.title": "BrickAITools Control Plane",
        "lang.toggle_aria": "Switch interface language (EN / RU)",
        "status.connecting": "CONNECTING",
        "status.online": "ONLINE",
        "status.degraded": "DEGRADED",
        "theme.obsidian": "Theme: Obsidian",
        "theme.paper": "Theme: Paper",
        "action.refresh": "Refresh Status",
        "action.copy": "Copy",
        "action.copied": "Copied",
        "tabs.aria_label": "Control Plane Sections",
        "tabs.overview": "Overview",
        "tabs.doctor": "Doctor",
        "tabs.catalog": "Catalog",
        "tabs.memory": "Memory",
        "tabs.checkpoints": "Checkpoints",
        "tabs.studios": "Studios",
        "overview.aria_label": "System Metrics",
        "kpi.health.label": "Runtime Health",
        "kpi.health.healthy": "HEALTHY",
        "kpi.health.check": "CHECK",
        "kpi.resources.label": "Catalog Resources",
        "kpi.checkpoints.label": "Saved Checkpoints",
        "kpi.memory.label": "Episodic Memory",
        "kpi.memory.status.ready": "READY",
        "kpi.memory.status.ok": "OK",
        "kpi.memory.status.empty": "EMPTY",
        "kpi.memory.status.missing": "MISSING",
        "kpi.memory.status.unknown": "UNKNOWN",
        "panel.doctor.title": "01 / Doctor & Toolchain",
        "doctor.root_prefix": "root",
        "doctor.empty": "No tool metadata",
        "doctor.ready": "READY",
        "doctor.absent": "ABSENT",
        "panel.catalog.title": "02 / Resource Catalog",
        "catalog.count": "{count} matching",
        "catalog.search_placeholder": "Filter skills, tools, workflows, domains (e.g. playwright, fastapi, security)...",
        "catalog.kind_aria": "Filter resource kind",
        "catalog.kind.all": "All kinds",
        "catalog.kind.skill": "skill",
        "catalog.kind.tool": "tool",
        "catalog.kind.workflow": "workflow",
        "catalog.kind.knowledge": "knowledge",
        "catalog.kind.role": "role",
        "catalog.search_btn": "Search Catalog",
        "catalog.col.id": "ID",
        "catalog.col.kind": "Kind",
        "catalog.col.domain": "Domain",
        "catalog.col.state": "State",
        "catalog.col.title": "Title",
        "catalog.col.path": "Path",
        "catalog.loading": "Loading resource catalog...",
        "catalog.empty": "No matching resources.",
        "panel.checkpoints.title": "03 / Checkpoints & Spec-Gate",
        "checkpoints.count": "{count} active",
        "checkpoints.col.task_id": "Task ID",
        "checkpoints.col.status": "Status",
        "checkpoints.col.phase": "Phase",
        "checkpoints.col.spec": "Spec",
        "checkpoints.col.updated": "Updated",
        "checkpoints.empty": "No checkpoints recorded.",
        "checkpoints.spec.approved": "APPROVED",
        "checkpoints.spec.pending": "PENDING",
        "checkpoints.form.task_id": "Task ID",
        "checkpoints.form.task_id_placeholder": "task-001",
        "checkpoints.form.status": "Status",
        "checkpoints.status.in_progress": "in_progress",
        "checkpoints.status.blocked": "blocked",
        "checkpoints.status.completed": "completed",
        "checkpoints.form.phase": "Phase",
        "checkpoints.form.phase_placeholder": "implementation",
        "checkpoints.form.agent": "Agent",
        "checkpoints.form.agent_placeholder": "codex",
        "checkpoints.form.summary": "Spec Summary",
        "checkpoints.form.summary_placeholder": "Concise approved specification summary",
        "checkpoints.form.spec_approved": "spec_approved",
        "checkpoints.form.submit": "Save Checkpoint",
        "checkpoints.feedback.saved": "Saved checkpoint {task_id}.",
        "checkpoints.feedback.error": "Error: {message}",
        "checkpoints.feedback.failed": "Failed to save checkpoint.",
        "panel.memory.title": "04 / Memory — Global & Local Search",
        "memory.badge_default": "FTS5 BM25",
        "memory.hits": "{count} hits",
        "memory.search_placeholder": "Search ADRs, instincts, stack facts, postmortems...",
        "memory.search_btn": "Query Memory",
        "memory.empty_initial": "Enter a query to search local (.brickai/memory.db) and global (~/.brickai/memory.db) stores.",
        "memory.empty_blank": "Enter a search query above.",
        "memory.empty_no_match": 'No memory entries matched "{query}".',
        "memory.origin.local": "LOCAL",
        "memory.origin.global": "GLOBAL",
        "panel.studios.title": "05 / Studios — Quick Commands",
        "panel.studios.badge": "Web · Deck · Video · MCP",
        "studios.group.host": "Host & Control Plane",
        "studios.group.mcp": "MCP Server (stdio JSON-RPC 2.0)",
        "studios.group.web": "Web Studio (Build + Anti-AI-Slop Audit)",
        "studios.group.deck": "Deck Studio (Slidev / Reveal.js / Marp)",
        "studios.group.video": "Video Studio (Hyperframes / Motion Canvas / Manim + TTS)",
    },
    "ru": {
        "page.title": "BrickAITools v{version} — Панель управления",
        "brand.title": "Панель управления BrickAITools",
        "lang.toggle_aria": "Переключить язык интерфейса (EN / RU)",
        "status.connecting": "ПОДКЛЮЧЕНИЕ",
        "status.online": "В СЕТИ",
        "status.degraded": "СБОЙ",
        "theme.obsidian": "Тема: Обсидиан",
        "theme.paper": "Тема: Бумага",
        "action.refresh": "Обновить статус",
        "action.copy": "Копировать",
        "action.copied": "Скопировано",
        "tabs.aria_label": "Разделы панели управления",
        "tabs.overview": "Обзор",
        "tabs.doctor": "Диагностика",
        "tabs.catalog": "Каталог",
        "tabs.memory": "Память",
        "tabs.checkpoints": "Чекпоинты",
        "tabs.studios": "Студии",
        "overview.aria_label": "Обзор метрик системы",
        "kpi.health.label": "Состояние среды",
        "kpi.health.healthy": "НОРМА",
        "kpi.health.check": "ПРОВЕРКА",
        "kpi.resources.label": "Ресурсы каталога",
        "kpi.checkpoints.label": "Сохранённые чекпоинты",
        "kpi.memory.label": "Эпизодическая память",
        "kpi.memory.status.ready": "ГОТОВО",
        "kpi.memory.status.ok": "ОК",
        "kpi.memory.status.empty": "ПУСТО",
        "kpi.memory.status.missing": "ОТСУТСТВУЕТ",
        "kpi.memory.status.unknown": "НЕИЗВЕСТНО",
        "panel.doctor.title": "01 / Диагностика и инструменты",
        "doctor.root_prefix": "корень",
        "doctor.empty": "Нет данных об инструментах",
        "doctor.ready": "ГОТОВ",
        "doctor.absent": "НЕТ",
        "panel.catalog.title": "02 / Каталог ресурсов",
        "catalog.count": "{count} найдено",
        "catalog.search_placeholder": "Фильтр навыков, инструментов, сценариев, доменов (напр. playwright, fastapi, security)...",
        "catalog.kind_aria": "Фильтр по типу ресурса",
        "catalog.kind.all": "Все типы",
        "catalog.kind.skill": "навык",
        "catalog.kind.tool": "инструмент",
        "catalog.kind.workflow": "сценарий",
        "catalog.kind.knowledge": "знания",
        "catalog.kind.role": "роль",
        "catalog.search_btn": "Поиск в каталоге",
        "catalog.col.id": "ID",
        "catalog.col.kind": "Тип",
        "catalog.col.domain": "Домен",
        "catalog.col.state": "Статус",
        "catalog.col.title": "Название",
        "catalog.col.path": "Путь",
        "catalog.loading": "Загрузка каталога ресурсов...",
        "catalog.empty": "Совпадающие ресурсы не найдены.",
        "panel.checkpoints.title": "03 / Чекпоинты и Spec-Gate",
        "checkpoints.count": "{count} активн.",
        "checkpoints.col.task_id": "ID задачи",
        "checkpoints.col.status": "Статус",
        "checkpoints.col.phase": "Фаза",
        "checkpoints.col.spec": "Спека",
        "checkpoints.col.updated": "Обновлено",
        "checkpoints.empty": "Чекпоинты ещё не записаны.",
        "checkpoints.spec.approved": "ОДОБРЕНО",
        "checkpoints.spec.pending": "ОЖИДАЕТ",
        "checkpoints.form.task_id": "ID задачи",
        "checkpoints.form.task_id_placeholder": "task-001",
        "checkpoints.form.status": "Статус",
        "checkpoints.status.in_progress": "в работе (in_progress)",
        "checkpoints.status.blocked": "заблокировано (blocked)",
        "checkpoints.status.completed": "завершено (completed)",
        "checkpoints.form.phase": "Фаза",
        "checkpoints.form.phase_placeholder": "реализация",
        "checkpoints.form.agent": "Агент",
        "checkpoints.form.agent_placeholder": "codex",
        "checkpoints.form.summary": "Краткая спецификация",
        "checkpoints.form.summary_placeholder": "Краткое описание утверждённой спецификации",
        "checkpoints.form.spec_approved": "спека утверждена",
        "checkpoints.form.submit": "Сохранить чекпоинт",
        "checkpoints.feedback.saved": "Чекпоинт {task_id} сохранён.",
        "checkpoints.feedback.error": "Ошибка: {message}",
        "checkpoints.feedback.failed": "Не удалось сохранить чекпоинт.",
        "panel.memory.title": "04 / Память — Глобальный и локальный поиск",
        "memory.badge_default": "FTS5 BM25",
        "memory.hits": "{count} совпад.",
        "memory.search_placeholder": "Поиск ADR, инстинктов, фактов стека, постмортемов...",
        "memory.search_btn": "Искать в памяти",
        "memory.empty_initial": "Введите запрос для поиска по локальному (.brickai/memory.db) и глобальному (~/.brickai/memory.db) хранилищам.",
        "memory.empty_blank": "Введите поисковый запрос выше.",
        "memory.empty_no_match": 'По запросу «{query}» записей не найдено.',
        "memory.origin.local": "ЛОКАЛЬН.",
        "memory.origin.global": "ГЛОБАЛЬН.",
        "panel.studios.title": "05 / Студии — Быстрые команды",
        "panel.studios.badge": "Web · Deck · Video · MCP",
        "studios.group.host": "Хост и панель управления",
        "studios.group.mcp": "MCP-сервер (stdio JSON-RPC 2.0)",
        "studios.group.web": "Web Studio (Сборка + Anti-AI-Slop аудит)",
        "studios.group.deck": "Deck Studio (Slidev / Reveal.js / Marp)",
        "studios.group.video": "Video Studio (Hyperframes / Motion Canvas / Manim + TTS)",
    },
}

_CONTROL_PLANE_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en" data-theme="obsidian">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>BrickAITools v__BRICKAI_VERSION__ — Control Plane</title>
  <style>
    :root {
      --obsidian: #09090b;
      --paper: #f5f5f4;
      --bg: #09090b;
      --surface: #111114;
      --surface-alt: #18181b;
      --fg: #f5f5f4;
      --muted: #a1a1aa;
      --hairline: #27272a;
      --accent: #ea580c;
      --accent-ink: #ffffff;
      --ok: #d4d4d8;
      --radius: 2px;
      --font-sans: "Inter", "IBM Plex Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      --font-mono: "IBM Plex Mono", "SF Mono", "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
    }

    [data-theme="paper"] {
      --bg: #f5f5f4;
      --surface: #ffffff;
      --surface-alt: #e7e5e4;
      --fg: #09090b;
      --muted: #57534e;
      --hairline: #d6d3d1;
      --accent: #ea580c;
      --accent-ink: #ffffff;
      --ok: #292524;
    }

    *, *::before, *::after {
      box-sizing: border-box;
    }

    html, body {
      margin: 0;
      padding: 0;
      background: var(--bg);
      color: var(--fg);
      font-family: var(--font-sans);
      font-size: 14px;
      line-height: 1.5;
      overflow-x: clip;
      -webkit-font-smoothing: antialiased;
    }

    .mono, .num, code, pre, input, select, textarea, th, td {
      font-variant-numeric: tabular-nums;
    }

    .mono, code, pre {
      font-family: var(--font-mono);
    }

    .topbar {
      border-bottom: 1px solid var(--hairline);
      background: var(--surface);
      position: sticky;
      top: 0;
      z-index: 20;
    }

    .topbar-inner {
      max-width: 1280px;
      width: 100%;
      margin: 0 auto;
      padding: 12px 20px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-wrap: wrap;
    }

    .brand {
      display: flex;
      align-items: center;
      gap: 10px;
      min-width: 0;
    }

    .brand-title {
      font-size: 13px;
      font-weight: 600;
      letter-spacing: 0.06em;
      text-transform: uppercase;
    }

    .badge {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 2px 8px;
      border: 1px solid var(--hairline);
      border-radius: var(--radius);
      font-family: var(--font-mono);
      font-size: 11px;
      letter-spacing: 0.04em;
      text-transform: uppercase;
      color: var(--muted);
      background: var(--surface-alt);
    }

    .badge-accent {
      border-color: var(--accent);
      color: var(--accent);
      background: transparent;
    }

    .topbar-actions {
      display: flex;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
    }

    button, .btn {
      appearance: none;
      border: 1px solid var(--hairline);
      border-radius: var(--radius);
      background: var(--surface-alt);
      color: var(--fg);
      font-family: var(--font-mono);
      font-size: 12px;
      padding: 6px 12px;
      cursor: pointer;
      transition: border-color 120ms ease, background-color 120ms ease, color 120ms ease;
    }

    button:hover, .btn:hover {
      border-color: var(--accent);
    }

    .btn-primary {
      background: var(--accent);
      border-color: var(--accent);
      color: var(--accent-ink);
      font-weight: 600;
    }

    .btn-primary:hover {
      opacity: 0.92;
    }

    .shell {
      max-width: 1280px;
      width: 100%;
      margin: 0 auto;
      padding: 20px;
      display: grid;
      gap: 16px;
    }

    .kpi-grid {
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      border: 1px solid var(--hairline);
      background: var(--surface);
    }

    .kpi-cell {
      padding: 14px 16px;
      border-right: 1px solid var(--hairline);
      min-width: 0;
    }

    .kpi-cell:last-child {
      border-right: none;
    }

    .kpi-label {
      font-family: var(--font-mono);
      font-size: 11px;
      letter-spacing: 0.06em;
      text-transform: uppercase;
      color: var(--muted);
      margin-bottom: 6px;
    }

    .kpi-value {
      font-family: var(--font-mono);
      font-size: 22px;
      font-weight: 600;
      line-height: 1.2;
      color: var(--fg);
    }

    .kpi-sub {
      font-family: var(--font-mono);
      font-size: 11px;
      color: var(--muted);
      margin-top: 4px;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }

    .panel {
      border: 1px solid var(--hairline);
      background: var(--surface);
      border-radius: var(--radius);
      min-width: 0;
    }

    .panel-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-wrap: wrap;
      padding: 12px 16px;
      border-bottom: 1px solid var(--hairline);
      background: var(--surface-alt);
    }

    .panel-title {
      margin: 0;
      font-size: 12px;
      font-family: var(--font-mono);
      letter-spacing: 0.08em;
      text-transform: uppercase;
      font-weight: 600;
    }

    .panel-body {
      padding: 16px;
      min-width: 0;
    }

    .split-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 16px;
    }

    .tools-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
      border-top: 1px solid var(--hairline);
      border-left: 1px solid var(--hairline);
    }

    .tool-cell {
      padding: 10px 12px;
      border-right: 1px solid var(--hairline);
      border-bottom: 1px solid var(--hairline);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      font-family: var(--font-mono);
      font-size: 12px;
    }

    .dot {
      width: 7px;
      height: 7px;
      border-radius: 1px;
      background: var(--hairline);
      flex-shrink: 0;
    }

    .dot-active {
      background: var(--accent);
    }

    .controls-row {
      display: flex;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
      margin-bottom: 12px;
    }

    input[type="text"],
    input[type="search"],
    select,
    textarea {
      width: 100%;
      max-width: 100%;
      border: 1px solid var(--hairline);
      border-radius: var(--radius);
      background: var(--bg);
      color: var(--fg);
      padding: 8px 10px;
      font-family: var(--font-mono);
      font-size: 12px;
      outline: none;
    }

    input:focus, select:focus, textarea:focus {
      border-color: var(--accent);
    }

    .search-input {
      flex: 1 1 220px;
    }

    .table-wrap {
      width: 100%;
      max-width: 100%;
      overflow-x: auto;
      border: 1px solid var(--hairline);
    }

    table {
      width: 100%;
      border-collapse: collapse;
      text-align: left;
      font-size: 12px;
    }

    th, td {
      padding: 8px 10px;
      border-bottom: 1px solid var(--hairline);
      vertical-align: top;
    }

    th {
      font-family: var(--font-mono);
      font-size: 11px;
      letter-spacing: 0.05em;
      text-transform: uppercase;
      color: var(--muted);
      background: var(--surface-alt);
      font-weight: 600;
    }

    tr:last-child td {
      border-bottom: none;
    }

    .form-grid {
      display: grid;
      gap: 10px;
    }

    .form-row {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 10px;
    }

    label.field-label {
      display: block;
      font-family: var(--font-mono);
      font-size: 11px;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      color: var(--muted);
      margin-bottom: 4px;
    }

    .checkbox-row {
      display: flex;
      align-items: center;
      gap: 8px;
      font-family: var(--font-mono);
      font-size: 12px;
    }

    .checkbox-row input[type="checkbox"] {
      width: auto;
      accent-color: var(--accent);
    }

    .cmd-list {
      display: grid;
      gap: 8px;
    }

    .cmd-item {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      padding: 8px 10px;
      border: 1px solid var(--hairline);
      background: var(--bg);
      min-width: 0;
    }

    .cmd-meta {
      min-width: 0;
      flex: 1 1 auto;
    }

    .cmd-group {
      font-family: var(--font-mono);
      font-size: 10px;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--accent);
      margin-bottom: 2px;
    }

    .cmd-code {
      font-family: var(--font-mono);
      font-size: 12px;
      color: var(--fg);
      overflow-x: auto;
      white-space: nowrap;
      display: block;
    }

    .status-line {
      font-family: var(--font-mono);
      font-size: 12px;
      color: var(--muted);
      margin-top: 8px;
      min-height: 18px;
    }

    .memory-list {
      display: grid;
      gap: 8px;
    }

    .memory-card {
      border: 1px solid var(--hairline);
      background: var(--bg);
      padding: 10px 12px;
      border-radius: var(--radius);
    }

    .memory-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      flex-wrap: wrap;
      margin-bottom: 4px;
    }

    .muted {
      color: var(--muted);
    }

    .accent {
      color: var(--accent);
    }

    .tabs-bar {
      display: flex;
      align-items: center;
      gap: 6px;
      flex-wrap: wrap;
      border-bottom: 1px solid var(--hairline);
      padding-bottom: 10px;
    }

    .tab-btn {
      background: var(--surface);
      border: 1px solid var(--hairline);
      color: var(--muted);
      font-family: var(--font-mono);
      font-size: 11px;
      letter-spacing: 0.06em;
      text-transform: uppercase;
      padding: 6px 12px;
    }

    .tab-btn.is-active {
      background: var(--surface-alt);
      border-color: var(--accent);
      color: var(--fg);
    }

    .is-hidden {
      display: none !important;
    }

    .split-grid.single-col {
      grid-template-columns: minmax(0, 1fr);
    }

    @media (max-width: 860px) {
      .kpi-grid {
        grid-template-columns: repeat(2, minmax(0, 1fr));
      }
      .kpi-cell {
        border-bottom: 1px solid var(--hairline);
      }
      .split-grid, .form-row {
        grid-template-columns: minmax(0, 1fr);
      }
    }

    @media (max-width: 520px) {
      .kpi-grid {
        grid-template-columns: minmax(0, 1fr);
      }
      .kpi-cell {
        border-right: none;
      }
      .shell {
        padding: 12px;
      }
    }

    @media (prefers-reduced-motion: reduce) {
      *, *::before, *::after {
        animation-duration: 0.01ms !important;
        animation-iteration-count: 1 !important;
        transition-duration: 0.01ms !important;
        scroll-behavior: auto !important;
      }
    }
  </style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <div class="brand">
        <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
          <rect x="1" y="1" width="6" height="6" fill="#ea580c" />
          <rect x="9" y="1" width="6" height="6" fill="currentColor" opacity="0.35" />
          <rect x="1" y="9" width="6" height="6" fill="currentColor" opacity="0.35" />
          <rect x="9" y="9" width="6" height="6" fill="currentColor" />
        </svg>
        <span class="brand-title" data-i18n="brand.title">BrickAITools Control Plane</span>
        <span class="badge badge-accent">v__BRICKAI_VERSION__</span>
        <span id="health-pill" class="badge" data-i18n="status.connecting">CONNECTING</span>
      </div>
      <div class="topbar-actions">
        <button id="lang-toggle" type="button" data-i18n-aria-label="lang.toggle_aria" aria-label="Switch interface language (EN / RU)">
          <span data-lang-opt="en">EN</span><span class="muted"> | </span><span data-lang-opt="ru">RU</span>
        </button>
        <button id="theme-toggle" type="button" data-i18n="theme.obsidian">Theme: Obsidian</button>
        <button id="refresh-btn" class="btn-primary" type="button" data-i18n="action.refresh">Refresh Status</button>
      </div>
    </div>
  </header>

  <main class="shell">
    <nav class="tabs-bar" role="tablist" data-i18n-aria-label="tabs.aria_label" aria-label="Control Plane Sections">
      <button type="button" class="tab-btn is-active" role="tab" aria-selected="true" data-tab="overview" data-i18n="tabs.overview">Overview</button>
      <button type="button" class="tab-btn" role="tab" aria-selected="false" data-tab="doctor" data-i18n="tabs.doctor">Doctor</button>
      <button type="button" class="tab-btn" role="tab" aria-selected="false" data-tab="catalog" data-i18n="tabs.catalog">Catalog</button>
      <button type="button" class="tab-btn" role="tab" aria-selected="false" data-tab="memory" data-i18n="tabs.memory">Memory</button>
      <button type="button" class="tab-btn" role="tab" aria-selected="false" data-tab="checkpoints" data-i18n="tabs.checkpoints">Checkpoints</button>
      <button type="button" class="tab-btn" role="tab" aria-selected="false" data-tab="studios" data-i18n="tabs.studios">Studios</button>
    </nav>

    <section class="kpi-grid" data-panel="overview" data-i18n-aria-label="overview.aria_label" aria-label="System Metrics">
      <div class="kpi-cell">
        <div class="kpi-label" data-i18n="kpi.health.label">Runtime Health</div>
        <div id="kpi-health" class="kpi-value">--</div>
        <div id="kpi-python" class="kpi-sub">Python --</div>
      </div>
      <div class="kpi-cell">
        <div class="kpi-label" data-i18n="kpi.resources.label">Catalog Resources</div>
        <div id="kpi-resources" class="kpi-value">0</div>
        <div id="kpi-manifests" class="kpi-sub">manifests/resources.bundle.json</div>
      </div>
      <div class="kpi-cell">
        <div class="kpi-label" data-i18n="kpi.checkpoints.label">Saved Checkpoints</div>
        <div id="kpi-checkpoints" class="kpi-value">0</div>
        <div class="kpi-sub">.brickai/checkpoints/</div>
      </div>
      <div class="kpi-cell">
        <div class="kpi-label" data-i18n="kpi.memory.label">Episodic Memory</div>
        <div id="kpi-memory" class="kpi-value">--</div>
        <div id="kpi-memory-path" class="kpi-sub">.brickai/memory.db</div>
      </div>
    </section>

    <section id="doctor-panel" class="panel" data-panel="doctor" aria-labelledby="doctor-heading">
      <div class="panel-head">
        <h2 id="doctor-heading" class="panel-title" data-i18n="panel.doctor.title">01 / Doctor &amp; Toolchain</h2>
        <span id="workspace-root-label" class="badge">root: --</span>
      </div>
      <div class="panel-body">
        <div id="tools-grid" class="tools-grid"></div>
      </div>
    </section>

    <section id="catalog-panel" class="panel" data-panel="catalog" aria-labelledby="catalog-heading">
      <div class="panel-head">
        <h2 id="catalog-heading" class="panel-title" data-i18n="panel.catalog.title">02 / Resource Catalog</h2>
        <span id="catalog-count-label" class="badge">0 matching</span>
      </div>
      <div class="panel-body">
        <div class="controls-row">
          <input id="resource-query" class="search-input" type="search" data-i18n-placeholder="catalog.search_placeholder" placeholder="Filter skills, tools, workflows, domains (e.g. playwright, fastapi, security)..." />
          <select id="resource-kind" data-i18n-aria-label="catalog.kind_aria" aria-label="Filter resource kind" style="width: auto; min-width: 130px;">
            <option value="" data-i18n="catalog.kind.all">All kinds</option>
            <option value="skill" data-i18n="catalog.kind.skill">skill</option>
            <option value="tool" data-i18n="catalog.kind.tool">tool</option>
            <option value="workflow" data-i18n="catalog.kind.workflow">workflow</option>
            <option value="knowledge" data-i18n="catalog.kind.knowledge">knowledge</option>
            <option value="role" data-i18n="catalog.kind.role">role</option>
          </select>
          <button id="resource-search-btn" type="button" data-i18n="catalog.search_btn">Search Catalog</button>
        </div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th data-i18n="catalog.col.id">ID</th>
                <th data-i18n="catalog.col.kind">Kind</th>
                <th data-i18n="catalog.col.domain">Domain</th>
                <th data-i18n="catalog.col.state">State</th>
                <th data-i18n="catalog.col.title">Title</th>
                <th data-i18n="catalog.col.path">Path</th>
              </tr>
            </thead>
            <tbody id="resources-tbody">
              <tr><td colspan="6" class="muted" data-i18n="catalog.loading">Loading resource catalog...</td></tr>
            </tbody>
          </table>
        </div>
      </div>
    </section>

    <section id="split-grid" class="split-grid">
      <div id="checkpoints-panel" class="panel" data-panel="checkpoints" aria-labelledby="checkpoints-heading">
        <div class="panel-head">
          <h2 id="checkpoints-heading" class="panel-title" data-i18n="panel.checkpoints.title">03 / Checkpoints &amp; Spec-Gate</h2>
          <span id="checkpoint-count-label" class="badge">0 active</span>
        </div>
        <div class="panel-body">
          <div class="table-wrap" style="margin-bottom: 14px;">
            <table>
              <thead>
                <tr>
                  <th data-i18n="checkpoints.col.task_id">Task ID</th>
                  <th data-i18n="checkpoints.col.status">Status</th>
                  <th data-i18n="checkpoints.col.phase">Phase</th>
                  <th data-i18n="checkpoints.col.spec">Spec</th>
                  <th data-i18n="checkpoints.col.updated">Updated</th>
                </tr>
              </thead>
              <tbody id="checkpoints-tbody">
                <tr><td colspan="5" class="muted" data-i18n="checkpoints.empty">No checkpoints recorded.</td></tr>
              </tbody>
            </table>
          </div>
          <form id="checkpoint-form" class="form-grid">
            <div class="form-row">
              <div>
                <label class="field-label" for="cp-task-id" data-i18n="checkpoints.form.task_id">Task ID</label>
                <input id="cp-task-id" type="text" data-i18n-placeholder="checkpoints.form.task_id_placeholder" placeholder="task-001" required />
              </div>
              <div>
                <label class="field-label" for="cp-status" data-i18n="checkpoints.form.status">Status</label>
                <select id="cp-status">
                  <option value="in_progress" data-i18n="checkpoints.status.in_progress">in_progress</option>
                  <option value="blocked" data-i18n="checkpoints.status.blocked">blocked</option>
                  <option value="completed" data-i18n="checkpoints.status.completed">completed</option>
                </select>
              </div>
            </div>
            <div class="form-row">
              <div>
                <label class="field-label" for="cp-phase" data-i18n="checkpoints.form.phase">Phase</label>
                <input id="cp-phase" type="text" data-i18n-placeholder="checkpoints.form.phase_placeholder" placeholder="implementation" />
              </div>
              <div>
                <label class="field-label" for="cp-agent" data-i18n="checkpoints.form.agent">Agent</label>
                <input id="cp-agent" type="text" data-i18n-placeholder="checkpoints.form.agent_placeholder" placeholder="codex" />
              </div>
            </div>
            <div>
              <label class="field-label" for="cp-summary" data-i18n="checkpoints.form.summary">Spec Summary</label>
              <input id="cp-summary" type="text" data-i18n-placeholder="checkpoints.form.summary_placeholder" placeholder="Concise approved specification summary" />
            </div>
            <div class="controls-row" style="margin-bottom: 0; justify-content: space-between;">
              <label class="checkbox-row">
                <input id="cp-spec-approved" type="checkbox" />
                <span data-i18n="checkpoints.form.spec_approved">spec_approved</span>
              </label>
              <button class="btn-primary" type="submit" data-i18n="checkpoints.form.submit">Save Checkpoint</button>
            </div>
            <div id="cp-feedback" class="status-line"></div>
          </form>
        </div>
      </div>

      <div id="memory-panel" class="panel" data-panel="memory" aria-labelledby="memory-heading">
        <div class="panel-head">
          <h2 id="memory-heading" class="panel-title" data-i18n="panel.memory.title">04 / Memory — Global &amp; Local Search</h2>
          <span id="memory-count-label" class="badge" data-i18n="memory.badge_default">FTS5 BM25</span>
        </div>
        <div class="panel-body">
          <div class="controls-row">
            <input id="memory-query" class="search-input" type="search" data-i18n-placeholder="memory.search_placeholder" placeholder="Search ADRs, instincts, stack facts, postmortems..." />
            <button id="memory-search-btn" type="button" data-i18n="memory.search_btn">Query Memory</button>
          </div>
          <div id="memory-results" class="memory-list">
            <div class="memory-card muted mono" data-i18n="memory.empty_initial">Enter a query to search local (.brickai/memory.db) and global (~/.brickai/memory.db) stores.</div>
          </div>
        </div>
      </div>
    </section>

    <section id="studios-panel" class="panel" data-panel="studios" aria-labelledby="studios-heading">
      <div class="panel-head">
        <h2 id="studios-heading" class="panel-title" data-i18n="panel.studios.title">05 / Studios — Quick Commands</h2>
        <span class="badge" data-i18n="panel.studios.badge">Web · Deck · Video · MCP</span>
      </div>
      <div class="panel-body">
        <div id="studio-commands" class="cmd-list">
          <div class="cmd-item">
            <div class="cmd-meta">
              <div class="cmd-group" data-i18n="studios.group.host">Host &amp; Control Plane</div>
              <code class="cmd-code">brickai init --host all --apply &amp;&amp; brickai ui</code>
            </div>
            <button type="button" data-copy="brickai init --host all --apply &amp;&amp; brickai ui" data-i18n="action.copy">Copy</button>
          </div>
          <div class="cmd-item">
            <div class="cmd-meta">
              <div class="cmd-group" data-i18n="studios.group.mcp">MCP Server (stdio JSON-RPC 2.0)</div>
              <code class="cmd-code">brickai mcp serve --root .</code>
            </div>
            <button type="button" data-copy="brickai mcp serve --root ." data-i18n="action.copy">Copy</button>
          </div>
          <div class="cmd-item">
            <div class="cmd-meta">
              <div class="cmd-group" data-i18n="studios.group.web">Web Studio (Build + Anti-AI-Slop Audit)</div>
              <code class="cmd-code">brickai web-build --spec site.manifest.json --out-dir dist &amp;&amp; brickai web-verify --path dist</code>
            </div>
            <button type="button" data-copy="brickai web-build --spec site.manifest.json --out-dir dist &amp;&amp; brickai web-verify --path dist" data-i18n="action.copy">Copy</button>
          </div>
          <div class="cmd-item">
            <div class="cmd-meta">
              <div class="cmd-group" data-i18n="studios.group.deck">Deck Studio (Slidev / Reveal.js / Marp)</div>
              <code class="cmd-code">brickai deck init --engine slidev --out-dir deck &amp;&amp; brickai deck build --manifest deck/deck.manifest.json --out-dir deck/dist</code>
            </div>
            <button type="button" data-copy="brickai deck init --engine slidev --out-dir deck &amp;&amp; brickai deck build --manifest deck/deck.manifest.json --out-dir deck/dist" data-i18n="action.copy">Copy</button>
          </div>
          <div class="cmd-item">
            <div class="cmd-meta">
              <div class="cmd-group" data-i18n="studios.group.video">Video Studio (Hyperframes / Motion Canvas / Manim + TTS)</div>
              <code class="cmd-code">brickai video init --engine hyperframes --out-dir video &amp;&amp; brickai video build --manifest video/video.manifest.json --out-dir video/dist</code>
            </div>
            <button type="button" data-copy="brickai video init --engine hyperframes --out-dir video &amp;&amp; brickai video build --manifest video/video.manifest.json --out-dir video/dist" data-i18n="action.copy">Copy</button>
          </div>
        </div>
      </div>
    </section>
  </main>

  <script>
    (function () {
      const BRICKAI_VERSION = "__BRICKAI_VERSION__";
      const LANG_STORAGE_KEY = "brickai_ui_lang";
      const I18N = __BRICKAI_I18N__;
      const reducedMotion = Boolean(
        window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches
      );

      let currentLang = loadStoredLang();
      let currentTheme = document.documentElement.getAttribute("data-theme") === "paper" ? "paper" : "obsidian";
      let activeTab = "overview";
      let lastStatusPayload = null;
      let lastResourcesPayload = null;
      let lastMemoryState = { mode: "initial", query: "", rows: [] };
      let lastCpFeedback = null;

      function loadStoredLang() {
        try {
          const raw = window.localStorage && window.localStorage.getItem(LANG_STORAGE_KEY);
          if (raw === "ru" || raw === "en") {
            return raw;
          }
        } catch (_err) {
          // Ignore storage restrictions
        }
        return "en";
      }

      function saveStoredLang(lang) {
        try {
          if (window.localStorage) {
            window.localStorage.setItem(LANG_STORAGE_KEY, lang);
          }
        } catch (_err) {
          // Ignore storage restrictions
        }
      }

      function t(key, vars) {
        const dict = I18N[currentLang] || I18N.en;
        let text = dict[key];
        if (text == null) {
          text = (I18N.en && I18N.en[key]) || key;
        }
        if (vars) {
          Object.keys(vars).forEach(function (name) {
            text = text.split("{" + name + "}").join(String(vars[name]));
          });
        }
        return text;
      }

      function escapeHtml(value) {
        return String(value == null ? "" : value)
          .replace(/&/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;")
          .replace(/"/g, "&quot;")
          .replace(/'/g, "&#39;");
      }

      async function fetchJson(url, options) {
        try {
          const resp = await fetch(url, options);
          const data = await resp.json();
          return { status: resp.status, data: data };
        } catch (err) {
          return { status: 0, data: { ok: false, message: String(err) } };
        }
      }

      function translateMemoryStatus(rawStatus) {
        const key = String(rawStatus || "unknown").toLowerCase();
        const i18nKey = "kpi.memory.status." + key;
        const dict = I18N[currentLang] || I18N.en;
        if (Object.prototype.hasOwnProperty.call(dict, i18nKey)) {
          return dict[i18nKey];
        }
        return key.toUpperCase();
      }

      function translateCheckpointStatus(rawStatus) {
        const key = String(rawStatus || "");
        const i18nKey = "checkpoints.status." + key;
        const dict = I18N[currentLang] || I18N.en;
        if (Object.prototype.hasOwnProperty.call(dict, i18nKey)) {
          return dict[i18nKey];
        }
        return key || "--";
      }

      function renderDoctorTools(tools) {
        const grid = document.getElementById("tools-grid");
        const entries = Object.entries(tools || {});
        if (!entries.length) {
          grid.innerHTML = '<div class="tool-cell muted">' + escapeHtml(t("doctor.empty")) + "</div>";
          return;
        }
        grid.innerHTML = entries
          .map(function (pair) {
            const name = pair[0];
            const info = pair[1] || {};
            const installed = Boolean(info.installed);
            return (
              '<div class="tool-cell">' +
              '<span><span class="dot ' + (installed ? "dot-active" : "") + '" style="display:inline-block;margin-right:8px;"></span>' +
              escapeHtml(name) +
              "</span>" +
              '<span class="' + (installed ? "accent" : "muted") + '">' +
              escapeHtml(installed ? t("doctor.ready") : t("doctor.absent")) +
              "</span></div>"
            );
          })
          .join("");
      }

      function renderCheckpoints(items) {
        const tbody = document.getElementById("checkpoints-tbody");
        const countLabel = document.getElementById("checkpoint-count-label");
        const rows = Array.isArray(items) ? items : [];
        countLabel.textContent = t("checkpoints.count", { count: rows.length });
        if (!rows.length) {
          tbody.innerHTML = '<tr><td colspan="5" class="muted">' + escapeHtml(t("checkpoints.empty")) + "</td></tr>";
          return;
        }
        tbody.innerHTML = rows
          .map(function (item) {
            return (
              "<tr>" +
              '<td class="mono">' + escapeHtml(item.task_id) + "</td>" +
              '<td class="mono">' + escapeHtml(translateCheckpointStatus(item.status)) + "</td>" +
              '<td class="mono">' + escapeHtml(item.phase || "--") + "</td>" +
              '<td class="mono">' + escapeHtml(item.spec_approved ? t("checkpoints.spec.approved") : t("checkpoints.spec.pending")) + "</td>" +
              '<td class="mono muted">' + escapeHtml(String(item.updated_at || "").slice(0, 19)) + "</td>" +
              "</tr>"
            );
          })
          .join("");
      }

      function renderStatusFromPayload(payload) {
        const data = payload || {};
        const doctor = data.doctor || {};
        const healthy = Boolean(doctor.ok);

        document.getElementById("health-pill").textContent = t(healthy ? "status.online" : "status.degraded");
        document.getElementById("kpi-health").textContent = t(healthy ? "kpi.health.healthy" : "kpi.health.check");
        document.getElementById("kpi-python").textContent =
          "Python " + ((doctor.python && doctor.python.version) || "--");
        document.getElementById("kpi-resources").textContent = String(data.resource_count || 0);
        document.getElementById("kpi-checkpoints").textContent = String(
          Array.isArray(data.checkpoints) ? data.checkpoints.length : 0
        );
        document.getElementById("kpi-memory").textContent = translateMemoryStatus(
          doctor.memory_db && doctor.memory_db.status
        );
        document.getElementById("kpi-memory-path").textContent =
          (doctor.memory_db && doctor.memory_db.path) || ".brickai/memory.db";
        document.getElementById("workspace-root-label").textContent =
          t("doctor.root_prefix") + ": " + (data.root || ".");

        renderDoctorTools(doctor.optional_tools || {});
        renderCheckpoints(data.checkpoints || []);
      }

      function renderResourcesFromPayload(payload) {
        const data = payload || {};
        const items = Array.isArray(data.resources) ? data.resources : [];
        document.getElementById("catalog-count-label").textContent = t("catalog.count", { count: items.length });
        const tbody = document.getElementById("resources-tbody");
        if (!items.length) {
          tbody.innerHTML = '<tr><td colspan="6" class="muted">' + escapeHtml(t("catalog.empty")) + "</td></tr>";
          return;
        }
        tbody.innerHTML = items
          .slice(0, 120)
          .map(function (item) {
            return (
              "<tr>" +
              '<td class="mono">' + escapeHtml(item.id) + "</td>" +
              '<td class="mono">' + escapeHtml(item.kind) + "</td>" +
              '<td class="mono">' + escapeHtml(item.domain) + "</td>" +
              '<td class="mono">' + escapeHtml(item.verification) + "</td>" +
              "<td>" + escapeHtml(item.title) + "</td>" +
              '<td class="mono muted">' + escapeHtml(item.path) + "</td>" +
              "</tr>"
            );
          })
          .join("");
      }

      function renderMemoryState() {
        const container = document.getElementById("memory-results");
        const countLabel = document.getElementById("memory-count-label");
        if (lastMemoryState.mode === "initial") {
          countLabel.textContent = t("memory.badge_default");
          container.innerHTML = '<div class="memory-card muted mono">' + escapeHtml(t("memory.empty_initial")) + "</div>";
          return;
        }
        if (lastMemoryState.mode === "blank") {
          countLabel.textContent = t("memory.badge_default");
          container.innerHTML = '<div class="memory-card muted mono">' + escapeHtml(t("memory.empty_blank")) + "</div>";
          return;
        }
        const rows = Array.isArray(lastMemoryState.rows) ? lastMemoryState.rows : [];
        countLabel.textContent = t("memory.hits", { count: rows.length });
        if (!rows.length) {
          container.innerHTML =
            '<div class="memory-card muted mono">' +
            escapeHtml(t("memory.empty_no_match", { query: lastMemoryState.query })) +
            "</div>";
          return;
        }
        container.innerHTML = rows
          .map(function (row) {
            const rawOrigin = String(row.origin || "local").toLowerCase();
            const origin = rawOrigin === "global" ? t("memory.origin.global") : t("memory.origin.local");
            const score = typeof row.score === "number" ? row.score.toFixed(2) : "--";
            return (
              '<div class="memory-card">' +
              '<div class="memory-head">' +
              '<span class="mono"><strong>' + escapeHtml(row.title) + "</strong></span>" +
              '<span class="badge">' + escapeHtml(origin) + " · " + escapeHtml(row.kind) + " · " + escapeHtml(score) + "</span>" +
              "</div>" +
              '<div class="muted">' + escapeHtml(row.content) + "</div>" +
              "</div>"
            );
          })
          .join("");
      }

      function renderCpFeedback() {
        const feedback = document.getElementById("cp-feedback");
        if (!lastCpFeedback) {
          feedback.textContent = "";
          return;
        }
        if (lastCpFeedback.ok) {
          feedback.textContent = t("checkpoints.feedback.saved", { task_id: lastCpFeedback.taskId });
        } else {
          const msg = lastCpFeedback.message || t("checkpoints.feedback.failed");
          feedback.textContent = t("checkpoints.feedback.error", { message: msg });
        }
      }

      function updateLangToggleUi() {
        const toggleBtn = document.getElementById("lang-toggle");
        toggleBtn.setAttribute("data-active-lang", currentLang);
        toggleBtn.querySelectorAll("[data-lang-opt]").forEach(function (opt) {
          const isMatch = opt.getAttribute("data-lang-opt") === currentLang;
          opt.classList.toggle("accent", isMatch);
        });
      }

      function applyLanguage(lang) {
        currentLang = lang === "ru" || lang === "en" ? lang : "en";
        saveStoredLang(currentLang);
        document.documentElement.setAttribute("lang", currentLang);
        document.title = t("page.title", { version: BRICKAI_VERSION });

        document.querySelectorAll("[data-i18n]").forEach(function (el) {
          const key = el.getAttribute("data-i18n");
          if (key) {
            el.textContent = t(key);
          }
        });

        document.querySelectorAll("[data-i18n-placeholder]").forEach(function (el) {
          const key = el.getAttribute("data-i18n-placeholder");
          if (key) {
            el.setAttribute("placeholder", t(key));
          }
        });

        document.querySelectorAll("[data-i18n-aria-label]").forEach(function (el) {
          const key = el.getAttribute("data-i18n-aria-label");
          if (key) {
            el.setAttribute("aria-label", t(key));
          }
        });

        document.getElementById("theme-toggle").textContent = t(
          currentTheme === "paper" ? "theme.paper" : "theme.obsidian"
        );
        updateLangToggleUi();

        if (lastStatusPayload) {
          renderStatusFromPayload(lastStatusPayload);
        } else {
          document.getElementById("workspace-root-label").textContent = t("doctor.root_prefix") + ": --";
          document.getElementById("checkpoint-count-label").textContent = t("checkpoints.count", { count: 0 });
        }
        if (lastResourcesPayload) {
          renderResourcesFromPayload(lastResourcesPayload);
        } else {
          document.getElementById("catalog-count-label").textContent = t("catalog.count", { count: 0 });
        }
        renderMemoryState();
        renderCpFeedback();
      }

      function setActiveTab(tab) {
        activeTab = tab || "overview";
        const showAll = activeTab === "overview";
        document.querySelectorAll(".tab-btn[data-tab]").forEach(function (btn) {
          const selected = btn.getAttribute("data-tab") === activeTab;
          btn.classList.toggle("is-active", selected);
          btn.setAttribute("aria-selected", selected ? "true" : "false");
        });

        document.querySelectorAll("[data-panel]").forEach(function (panel) {
          const panelName = panel.getAttribute("data-panel");
          const visible = showAll || panelName === activeTab;
          panel.classList.toggle("is-hidden", !visible);
        });

        const splitGrid = document.getElementById("split-grid");
        const showCheckpoints = showAll || activeTab === "checkpoints";
        const showMemory = showAll || activeTab === "memory";
        splitGrid.classList.toggle("is-hidden", !showCheckpoints && !showMemory);
        splitGrid.classList.toggle("single-col", showCheckpoints !== showMemory);
      }

      async function loadStatus() {
        const res = await fetchJson("/api/status");
        lastStatusPayload = res.data || {};
        renderStatusFromPayload(lastStatusPayload);
      }

      async function loadResources() {
        const q = document.getElementById("resource-query").value || "";
        const kind = document.getElementById("resource-kind").value || "";
        const url =
          "/api/resources?q=" +
          encodeURIComponent(q) +
          (kind ? "&kind=" + encodeURIComponent(kind) : "");
        const res = await fetchJson(url);
        lastResourcesPayload = res.data || {};
        renderResourcesFromPayload(lastResourcesPayload);
      }

      async function searchMemory() {
        const q = (document.getElementById("memory-query").value || "").trim();
        if (!q) {
          lastMemoryState = { mode: "blank", query: "", rows: [] };
          renderMemoryState();
          return;
        }
        const res = await fetchJson("/api/memory?q=" + encodeURIComponent(q));
        const payload = res.data || {};
        const rows = Array.isArray(payload.results) ? payload.results : [];
        lastMemoryState = { mode: "results", query: q, rows: rows };
        renderMemoryState();
      }

      document.getElementById("checkpoint-form").addEventListener("submit", async function (ev) {
        ev.preventDefault();
        const payload = {
          task_id: document.getElementById("cp-task-id").value.trim(),
          status: document.getElementById("cp-status").value,
          phase: document.getElementById("cp-phase").value.trim(),
          agent: document.getElementById("cp-agent").value.trim(),
          spec_summary: document.getElementById("cp-summary").value.trim(),
          spec_approved: document.getElementById("cp-spec-approved").checked
        };
        const res = await fetchJson("/api/checkpoint", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload)
        });
        if (res.data && res.data.ok) {
          lastCpFeedback = { ok: true, taskId: payload.task_id, message: "" };
          renderCpFeedback();
          await loadStatus();
        } else {
          lastCpFeedback = { ok: false, taskId: payload.task_id, message: (res.data && res.data.message) || "" };
          renderCpFeedback();
        }
      });

      document.getElementById("lang-toggle").addEventListener("click", function () {
        applyLanguage(currentLang === "ru" ? "en" : "ru");
      });

      document.getElementById("theme-toggle").addEventListener("click", function () {
        const htmlEl = document.documentElement;
        currentTheme = htmlEl.getAttribute("data-theme") === "paper" ? "obsidian" : "paper";
        htmlEl.setAttribute("data-theme", currentTheme);
        this.textContent = t(currentTheme === "paper" ? "theme.paper" : "theme.obsidian");
      });

      document.querySelector(".tabs-bar").addEventListener("click", function (ev) {
        const btn = ev.target && ev.target.closest ? ev.target.closest("button[data-tab]") : null;
        if (!btn) {
          return;
        }
        setActiveTab(btn.getAttribute("data-tab") || "overview");
      });

      document.getElementById("refresh-btn").addEventListener("click", function () {
        loadStatus();
        loadResources();
      });

      document.getElementById("resource-search-btn").addEventListener("click", loadResources);
      document.getElementById("resource-kind").addEventListener("change", loadResources);
      document.getElementById("resource-query").addEventListener("keydown", function (ev) {
        if (ev.key === "Enter") {
          loadResources();
        }
      });

      document.getElementById("memory-search-btn").addEventListener("click", searchMemory);
      document.getElementById("memory-query").addEventListener("keydown", function (ev) {
        if (ev.key === "Enter") {
          searchMemory();
        }
      });

      document.getElementById("studio-commands").addEventListener("click", function (ev) {
        const btn = ev.target && ev.target.closest ? ev.target.closest("button[data-copy]") : null;
        if (!btn) {
          return;
        }
        const cmd = btn.getAttribute("data-copy") || "";
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(cmd).then(function () {
            btn.textContent = reducedMotion ? t("action.copied") : t("action.copied");
            window.setTimeout(function () {
              btn.textContent = t("action.copy");
            }, 1200);
          });
        }
      });

      applyLanguage(currentLang);
      setActiveTab(activeTab);
      loadStatus();
      loadResources();
    })();
  </script>
</body>
</html>
"""


def render_control_plane_html() -> str:
    """Render the self-contained, zero-AI-slop BrickAITools Control Plane HTML."""
    safe_i18n_json = json.dumps(I18N, ensure_ascii=False).replace("</", "<\\/")
    return (
        _CONTROL_PLANE_HTML_TEMPLATE
        .replace("__BRICKAI_VERSION__", html.escape(__version__))
        .replace("__BRICKAI_I18N__", safe_i18n_json)
    )


def _resolve_workspace_root(root: str | Path | None) -> Path:
    if root is not None:
        resolved = Path(root).resolve()
        if not resolved.is_dir():
            raise ValueError(f"Workspace root is not an existing directory: {resolved}")
        return resolved
    cwd = Path.cwd().resolve()
    for candidate in (cwd, *cwd.parents):
        if (
            (candidate / "pyproject.toml").is_file()
            or (candidate / "manifests").is_dir()
            or (candidate / ".git").exists()
            or (candidate / ".brickai").is_dir()
        ):
            return candidate
    return cwd


def _load_resources_bundle(workspace_root: Path) -> list[dict[str, Any]]:
    candidates = (
        workspace_root / "manifests" / "resources.bundle.json",
        repo_root(workspace_root) / "manifests" / "resources.bundle.json",
        repo_root() / "manifests" / "resources.bundle.json",
    )
    seen: set[Path] = set()
    for candidate in candidates:
        resolved = candidate.resolve(strict=False)
        if resolved in seen:
            continue
        seen.add(resolved)
        if resolved.is_file():
            try:
                doc = json.loads(resolved.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError):
                continue
            items = doc.get("resources") if isinstance(doc, dict) else None
            if isinstance(items, list):
                return [item for item in items if isinstance(item, dict)]
    return []


def _filter_resources(
    resources: list[dict[str, Any]],
    *,
    query: str = "",
    kind: str = "",
    domain: str = "",
) -> list[dict[str, Any]]:
    terms = [part for part in query.strip().lower().split() if part]
    norm_kind = kind.strip().lower()
    norm_domain = domain.strip().lower()

    matched: list[dict[str, Any]] = []
    for item in resources:
        if norm_kind and norm_kind != "all" and str(item.get("kind", "")).lower() != norm_kind:
            continue
        if norm_domain and norm_domain != "all" and str(item.get("domain", "")).lower() != norm_domain:
            continue
        if terms:
            tags = item.get("tags") if isinstance(item.get("tags"), list) else []
            haystack = " ".join(
                [
                    str(item.get("id", "")),
                    str(item.get("kind", "")),
                    str(item.get("domain", "")),
                    str(item.get("title", "")),
                    str(item.get("description", "")),
                    str(item.get("path", "")),
                    " ".join(str(tag) for tag in tags),
                ]
            ).lower()
            if not all(term in haystack for term in terms):
                continue
        matched.append(item)
    return matched


def _first_param(params: dict[str, list[str]], key: str, default: str = "") -> str:
    values = params.get(key)
    if not values:
        return default
    return values[0]


class _ControlPlaneHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        request_handler_class: type[BaseHTTPRequestHandler],
        *,
        workspace_root: Path,
    ) -> None:
        self.workspace_root = workspace_root
        super().__init__(server_address, request_handler_class)


class _ControlPlaneHandler(BaseHTTPRequestHandler):
    server: _ControlPlaneHTTPServer

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send_html(self, body: str, status: int = HTTPStatus.OK) -> None:
        encoded = body.encode("utf-8")
        self.send_response(int(status))
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(encoded)

    def _send_json(self, payload: dict[str, Any], status: int = HTTPStatus.OK) -> None:
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(int(status))
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(encoded)

    def _dispatch_devops(self, method: str, route: str, params: dict[str, list[str]]) -> bool:
        if not route.startswith("/api/v1/devops/"):
            return False
        from brickai.devops.api import handle_devops_request
        from brickai.devops.service import DevOpsIntelligenceService

        raw_body = b""
        if method in {"POST", "PUT", "PATCH"}:
            raw_len = self.headers.get("Content-Length")
            if raw_len:
                try:
                    content_length = int(raw_len)
                except ValueError:
                    self._send_json({"error": {"code": "INVALID_CONTENT_LENGTH", "message": "Invalid Content-Length"}}, HTTPStatus.BAD_REQUEST)
                    return True
                if content_length > 2 * 1024 * 1024:
                    self._send_json({"error": {"code": "PAYLOAD_TOO_LARGE", "message": "Payload exceeds 2 MiB limit."}}, HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
                    return True
                if content_length > 0:
                    raw_body = self.rfile.read(content_length)

        svc = DevOpsIntelligenceService(root=self.server.workspace_root)
        try:
            headers = {k: v for k, v in self.headers.items()}
            res = handle_devops_request(
                svc,
                method=method,
                path=route,
                query=params,
                raw_body=raw_body,
                headers=headers,
            )
            if res is None:
                return False
            status_code, payload = res
            self._send_json(payload, status_code)
            return True
        finally:
            svc.store.close()

    def do_DELETE(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        params = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
        if self._dispatch_devops("DELETE", parsed.path, params):
            return
        self._send_json(
            {"ok": False, "code": "NOT_FOUND", "message": f"Route not found: {parsed.path}"},
            HTTPStatus.NOT_FOUND,
        )

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        route = parsed.path
        params = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
        workspace_root = self.server.workspace_root

        if self._dispatch_devops("GET", route, params):
            return

        if route == "/":
            self._send_html(render_control_plane_html(), HTTPStatus.OK)
            return

        if route == "/api/status":
            doctor = doctor_report(root=workspace_root)
            checkpoints = list_checkpoints(root=workspace_root)
            resources = _load_resources_bundle(workspace_root)
            resource_count = len(resources) or int(
                doctor.get("manifests", {}).get("resource_count", 0)
            )
            self._send_json(
                {
                    "ok": True,
                    "version": __version__,
                    "root": str(workspace_root),
                    "doctor": doctor,
                    "checkpoints": checkpoints,
                    "resource_count": resource_count,
                },
                HTTPStatus.OK,
            )
            return

        if route == "/api/resources":
            query = _first_param(params, "q", "")
            kind = _first_param(params, "kind", "")
            domain = _first_param(params, "domain", "")
            limit_raw = _first_param(params, "limit", "").strip()

            all_resources = _load_resources_bundle(workspace_root)
            filtered = _filter_resources(
                all_resources,
                query=query,
                kind=kind,
                domain=domain,
            )
            if limit_raw:
                try:
                    limit = int(limit_raw)
                except ValueError:
                    self._send_json(
                        {"ok": False, "code": "INVALID_LIMIT", "message": "limit must be an integer."},
                        HTTPStatus.BAD_REQUEST,
                    )
                    return
                if limit < 0:
                    self._send_json(
                        {"ok": False, "code": "INVALID_LIMIT", "message": "limit must be >= 0."},
                        HTTPStatus.BAD_REQUEST,
                    )
                    return
                filtered = filtered[:limit]

            self._send_json(
                {
                    "ok": True,
                    "query": query,
                    "total": len(all_resources),
                    "count": len(filtered),
                    "resources": filtered,
                },
                HTTPStatus.OK,
            )
            return

        if route == "/api/memory":
            query = _first_param(params, "q", "")
            kind_raw = _first_param(params, "kind", "").strip()
            kind = kind_raw or None
            if kind is not None and kind not in VALID_KINDS:
                self._send_json(
                    {
                        "ok": False,
                        "code": "INVALID_MEMORY_KIND",
                        "message": f"Invalid memory kind {kind!r}; expected one of {sorted(VALID_KINDS)}.",
                    },
                    HTTPStatus.BAD_REQUEST,
                )
                return

            limit_raw = _first_param(params, "limit", "20").strip()
            try:
                limit = int(limit_raw)
            except ValueError:
                self._send_json(
                    {"ok": False, "code": "INVALID_LIMIT", "message": "limit must be an integer."},
                    HTTPStatus.BAD_REQUEST,
                )
                return
            if limit < 0 or limit > 200:
                self._send_json(
                    {"ok": False, "code": "INVALID_LIMIT", "message": "limit must be between 0 and 200."},
                    HTTPStatus.BAD_REQUEST,
                )
                return

            include_expired = _first_param(params, "include_expired", "false").strip().lower() in {
                "1",
                "true",
                "yes",
            }
            rows = memory_query(
                query,
                kind=kind,
                limit=limit,
                include_expired=include_expired,
                root=workspace_root,
                include_global=True,
            )
            self._send_json(
                {
                    "ok": True,
                    "query": query,
                    "include_global": True,
                    "count": len(rows),
                    "results": rows,
                },
                HTTPStatus.OK,
            )
            return

        self._send_json(
            {"ok": False, "code": "NOT_FOUND", "message": f"Route not found: {route}"},
            HTTPStatus.NOT_FOUND,
        )

    def do_POST(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        route = parsed.path
        params = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
        workspace_root = self.server.workspace_root

        if self._dispatch_devops("POST", route, params):
            return

        if route != "/api/checkpoint":
            self._send_json(
                {"ok": False, "code": "NOT_FOUND", "message": f"Route not found: {route}"},
                HTTPStatus.NOT_FOUND,
            )
            return

        raw_len = self.headers.get("Content-Length")
        if raw_len is None:
            self._send_json(
                {"ok": False, "code": "MISSING_CONTENT_LENGTH", "message": "Content-Length header is required."},
                HTTPStatus.BAD_REQUEST,
            )
            return
        try:
            content_length = int(raw_len)
        except ValueError:
            self._send_json(
                {"ok": False, "code": "INVALID_CONTENT_LENGTH", "message": "Content-Length must be an integer."},
                HTTPStatus.BAD_REQUEST,
            )
            return
        if content_length < 0:
            self._send_json(
                {"ok": False, "code": "INVALID_CONTENT_LENGTH", "message": "Content-Length must be non-negative."},
                HTTPStatus.BAD_REQUEST,
            )
            return
        if content_length > MAX_POST_BODY_BYTES:
            self._send_json(
                {
                    "ok": False,
                    "code": "PAYLOAD_TOO_LARGE",
                    "message": f"Request body exceeds {MAX_POST_BODY_BYTES} bytes.",
                },
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
            )
            return

        raw_body = self.rfile.read(content_length)
        try:
            body = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self._send_json(
                {"ok": False, "code": "INVALID_JSON", "message": f"Malformed JSON payload: {exc}"},
                HTTPStatus.BAD_REQUEST,
            )
            return

        if not isinstance(body, dict):
            self._send_json(
                {"ok": False, "code": "INVALID_JSON", "message": "JSON body must be an object."},
                HTTPStatus.BAD_REQUEST,
            )
            return

        task_id = body.get("task_id")
        if not isinstance(task_id, str) or not task_id.strip():
            self._send_json(
                {"ok": False, "code": "INVALID_TASK_ID", "message": "task_id must be a non-empty string."},
                HTTPStatus.BAD_REQUEST,
            )
            return

        if "data" in body:
            extra_keys = set(body.keys()) - {"task_id", "data"}
            if extra_keys:
                self._send_json(
                    {
                        "ok": False,
                        "code": "INVALID_CHECKPOINT",
                        "message": f"Unexpected top-level keys alongside 'data': {sorted(extra_keys)}",
                    },
                    HTTPStatus.BAD_REQUEST,
                )
                return
            cp_data = body["data"]
            if not isinstance(cp_data, dict):
                self._send_json(
                    {"ok": False, "code": "INVALID_CHECKPOINT", "message": "'data' must be a JSON object."},
                    HTTPStatus.BAD_REQUEST,
                )
                return
        else:
            cp_data = {k: v for k, v in body.items() if k != "task_id"}

        try:
            record = save_checkpoint(task_id, cp_data, root=workspace_root)
        except PolicyViolation as exc:
            self._send_json(
                {
                    "ok": False,
                    "code": exc.code,
                    "message": exc.message,
                    "remediation": exc.remediation,
                },
                HTTPStatus.FORBIDDEN,
            )
            return
        except (ValueError, TypeError) as exc:
            self._send_json(
                {"ok": False, "code": "INVALID_CHECKPOINT", "message": str(exc)},
                HTTPStatus.BAD_REQUEST,
            )
            return

        self._send_json({"ok": True, "checkpoint": record}, HTTPStatus.OK)


def create_ui_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    root: str | Path | None = None,
) -> ThreadingHTTPServer:
    """Create a configured ThreadingHTTPServer for the BrickAITools Control Plane."""
    if not isinstance(host, str) or not host.strip():
        raise ValueError("host must be a non-empty string")
    if isinstance(port, bool) or not isinstance(port, int) or not (0 <= port <= 65535):
        raise ValueError("port must be an integer between 0 and 65535")

    workspace_root = _resolve_workspace_root(root)
    return _ControlPlaneHTTPServer(
        (host.strip(), port),
        _ControlPlaneHandler,
        workspace_root=workspace_root,
    )


def serve_ui(
    host: str = "127.0.0.1",
    port: int = 8765,
    open_browser: bool = True,
    root: str | Path | None = None,
) -> int:
    """Start the local BrickAITools Control Plane server and block until interrupted."""
    server = create_ui_server(host=host, port=port, root=root)
    actual_host, actual_port = server.server_address[:2]
    browser_host = "127.0.0.1" if actual_host in ("0.0.0.0", "::", "") else str(actual_host)
    url = f"http://{browser_host}:{actual_port}/"
    print(f"BrickAITools v{__version__} Control Plane listening at {url}", flush=True)

    if open_browser:
        timer = threading.Timer(0.15, lambda: webbrowser.open(url))
        timer.daemon = True
        timer.start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
