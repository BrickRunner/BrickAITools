---
name: growth-seo-analytics
description: Implement technical SEO and privacy-friendly analytics with semantic HTML, OpenGraph/Satori cards, sitemap.xml, robots.txt, JSON-LD structured data, and Core Web Vitals checks.
tier: domain-pack
pack: growth-seo-analytics
triggers:
  - seo
  - opengraph
  - satori
  - sitemap
  - robots.txt
  - json-ld
  - analytics
  - core web vitals
required_tools:
  - brickai_detect_stack
  - brickai_patch
  - brickai_verify_claim
max_tokens: 900
---

# Growth, SEO & Analytics

## When to use

Use when optimizing public web pages for search indexing, social link previews, structured metadata, Core Web Vitals, or privacy-respecting product analytics.

## Procedure

1. **Enforce semantic HTML and canonical metadata**:
   - Use a single `<h1>` per page, logical heading hierarchy, `<main>`/`<nav>`/`<article>` landmarks, and descriptive `alt` text.
   - Emit unique `<title>`, `<meta name="description">`, and `<link rel="canonical">` tags per route, plus `noindex` on private/auth/preview pages.
2. **Generate OpenGraph cards, sitemaps, and JSON-LD**:
   - Produce OpenGraph and Twitter card metadata (`og:title`, `og:description`, `og:image`, `twitter:card`) using dynamic generators like `satori` / `@vercel/og` where appropriate.
   - Maintain accurate `sitemap.xml` and `robots.txt` routes, and embed valid `application/ld+json` structured data (Organization, Article, Product, BreadcrumbList) matching visible page content.
3. **Protect Core Web Vitals and user privacy**:
   - Prevent CLS with explicit media dimensions, optimize LCP hero assets (`fetchpriority="high"`, modern formats), and keep INP low by deferring non-critical scripts.
   - Configure privacy-friendly analytics (no unnecessary PII in events, honor consent/DNT policies, non-blocking script loading).

## Completion

Growth/SEO work is complete when metadata, `sitemap.xml`, `robots.txt`, JSON-LD, and OpenGraph previews validate without errors and Core Web Vitals budgets pass.
