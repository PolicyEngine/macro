# Replication summary

- Posterior draws: 10000; accepted identified draws: 652 (acceptance rate 6.5%); lags: 4; seed: 20260812.
- Importance-weight effective sample size (ESS): 267.8.
- Sample: 1992Q1–2025Q1 (133 quarters).
- Hyperparameters: lam = 0.2000, mu = 1.0000, theta = 1.0000.

## FEVD at the 1-year horizon (4-quarter-ahead forecast error)

Sum of the per-shock posterior medians, renormalised to 100%. This is the historical presentation and is kept for continuity, but the median of a sum is not the sum of medians -- see the posterior table below for the group share formed on each draw.

| Variable | Identified global | Identified domestic | Unidentified |
|---|---|---|---|
| UK GDP | 39.4% | 40.2% | 20.4% |
| UK CPI | 59.4% | 21.6% | 18.9% |

### Posterior of the group share (formed per draw)

The same 4-quarter-ahead shares, but summed over each group **on every accepted draw** before quantiles are taken. This is the quantity the ~40% / ~50% claim is about and it comes with a band; the point estimates differ from the table above because the median of a sum is not the sum of medians.

The **mean** column is the paper-comparable statistic: the paper's Figure 4 plots the *mean* of the decompositions and its note states the gap to 100% is the unidentified shocks, so its shares are of TOTAL forecast-error variance and are not renormalised over the identified shocks.

| Variable | Group | Mean | Median | 68% band | 90% band |
|---|---|---|---|---|---|
| UK GDP | global | 37.7% | 37.0% | [21.4%, 52.7%] | [14.5%, 66.5%] |
| UK GDP | domestic | 39.6% | 43.0% | [20.1%, 55.9%] | [8.6%, 64.5%] |
| UK GDP | unidentified | 22.7% | 19.4% | [6.1%, 40.6%] | [1.8%, 55.8%] |
| UK CPI | global | 52.2% | 53.6% | [36.6%, 67.0%] | [21.5%, 78.6%] |
| UK CPI | domestic | 25.1% | 25.2% | [12.1%, 37.2%] | [5.5%, 44.4%] |
| UK CPI | unidentified | 22.7% | 19.5% | [6.2%, 41.7%] | [1.8%, 57.6%] |

Paper benchmark: identified global shocks explain roughly ~40% of UK GDP and ~50% of UK CPI variation one year after the shocks. Compare against the **mean** column above, not the renormalised table: on the paper's own definition the global share here is 37.7% of UK GDP and 52.2% of UK CPI. Both posterior bands are wide, so closeness to the paper is weak evidence.

Note on the domestic ranking: the paper's prose says UK monetary policy is the largest domestic contributor, and it publishes no FEVD table. Read approximately off its Figure 4 at one year, monetary policy explains about 20% of UK GDP (UK supply about 10%, UK demand about 9%) and about 9% of UK CPI (UK demand about 14%, UK supply about 5%). Here (posterior means, table below) monetary policy explains 11.2% of UK GDP (UK supply 18.8%, UK demand 9.6%) and 7.0% of UK CPI (UK demand 8.2%, UK supply 9.9%). The clearest open discrepancy is the monetary-policy share of UK GDP, well below the paper's; the read-offs are visual, so treat this as unresolved rather than as a known defect.

## Detailed 1-year FEVD (posterior mean, %)

Per-draw shares averaged over the accepted draws (importance-weighted). Rows sum to 100 without rescaling; this is the statistic the paper's Figure 4 plots.

| Variable | World demand | World energy | World supply | Unident. global | UK demand | UK supply | UK mon. pol. | Unident. UK |
|---|---|---|---|---|---|---|---|---|
| World GDP | 28.9 | 26.0 | 23.9 | 19.9 | 0.3 | 0.3 | 0.3 | 0.4 |
| World CPI | 48.4 | 22.3 | 5.7 | 22.6 | 0.2 | 0.3 | 0.3 | 0.3 |
| Oil price | 20.3 | 30.6 | 26.9 | 21.2 | 0.3 | 0.2 | 0.2 | 0.3 |
| Bank Rate | 25.3 | 7.6 | 5.9 | 14.4 | 15.8 | 9.3 | 9.3 | 12.4 |
| Exch. rate | 6.3 | 8.8 | 4.9 | 7.1 | 18.4 | 16.3 | 18.2 | 20.0 |
| UK CPISA | 27.7 | 16.8 | 7.7 | 14.2 | 8.2 | 9.9 | 7.0 | 8.6 |
| CPI Energy | 23.3 | 18.7 | 0.2 | 12.4 | 9.4 | 12.1 | 11.6 | 12.4 |
| UK GDP | 16.3 | 13.0 | 8.5 | 10.5 | 9.6 | 18.8 | 11.2 | 12.2 |

Figures: fig2_irf_world.png, fig3_irf_uk.png, fig4_fevd.png, fig5_shocks.png, fig6_hist_decomp.png.
