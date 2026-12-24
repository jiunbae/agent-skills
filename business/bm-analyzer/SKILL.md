---
name: bm-analyzer
description: Analyzes the current repository's service from a business model perspective. Covers revenue, market, user value and growth perspectives and suggests monetization strategies. Use for "BM 분석", "수익화 분석", "비즈니스 모델 분석" requests.
---

# Business Model Analyzer

BM analysis from four perspectives, with monetization recommendations.

## Perspectives

| Perspective | Focus | Output |
|-------|-------|--------|
| Revenue Strategist | Pricing, monetization | Revenue model options |
| Market Analyst | Competition, positioning | Market opportunity |
| User Value Analyst | Value proposition | User segments, needs |
| Growth Strategist | Acquisition, retention | Growth levers |

## Workflow

### Step 1: Codebase Analysis

Extract from code:
- Core features (routes, components)
- Data models (what's stored)
- Integrations (external services)
- User flows (auth, onboarding)

### Step 2: Analyze each perspective

Cover all four perspectives yourself, from the same code evidence. Use parallel
sub-agents only when the user asks for independent or multi-agent analysis.

### Step 3: Synthesize

Combine analyses into unified report:
- Value proposition summary
- Revenue model recommendations
- Market positioning
- Growth strategy

## Output Format

```markdown
# BM Analysis: {Project}

## Value Proposition
What unique value does this provide?

## Revenue Models
1. **{model}**: {why it fits this service's users and cost structure}
2. **{model}**: {why it fits, and what it trades off against #1}

## Market Position
- Target: {segment}
- Competitors: {list}
- Differentiator: {unique feature}

## Growth Strategy
- Acquisition: {channels}
- Retention: {tactics}
- Expansion: {upsell opportunities}

## Recommendations
1. Start with {model}
2. Focus on {segment}
3. Build {feature} for monetization
```

## Best Practices

- Prioritize recommendations by feasibility
- Include rough revenue estimates
