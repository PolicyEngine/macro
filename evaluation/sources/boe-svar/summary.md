# Replication summary

- Posterior draws: 10000; accepted identified draws: 576 (acceptance rate 5.8%); lags: 4; seed: 20260812.
- Importance-weight effective sample size (ESS): 220.8.
- Sample: 1992Q1–2025Q3 (135 quarters).
- Hyperparameters: lam = 0.2000, mu = 1.0000, theta = 1.0000.

## FEVD at the 1-year horizon (4-quarter-ahead forecast error)

Sum of the per-shock posterior medians, renormalised to 100%. This is the historical presentation and is kept for continuity, but the median of a sum is not the sum of medians -- see the posterior table below for the group share formed on each draw.

| Variable | Identified global | Identified domestic | Unidentified |
|---|---|---|---|
| UK GDP | 38.9% | 39.5% | 21.6% |
| UK CPI | 54.2% | 21.7% | 24.1% |

### Posterior of the group share (formed per draw)

The same 4-quarter-ahead shares, but summed over each group **on every accepted draw** before quantiles are taken. This is the quantity the ~40% / ~50% claim is about and it comes with a band; the point estimates differ from the table above because the median of a sum is not the sum of medians.

The **mean** column is the paper-comparable statistic: the paper's Figure 4 plots the *mean* of the decompositions and its note states the gap to 100% is the unidentified shocks, so its shares are of TOTAL forecast-error variance and are not renormalised over the identified shocks.

| Variable | Group | Mean | Median | 68% band | 90% band |
|---|---|---|---|---|---|
| UK GDP | global | 34.8% | 34.2% | [20.9%, 48.8%] | [10.3%, 62.4%] |
| UK GDP | domestic | 41.1% | 42.9% | [23.2%, 58.6%] | [10.7%, 64.4%] |
| UK GDP | unidentified | 24.1% | 19.6% | [5.8%, 44.6%] | [2.2%, 60.4%] |
| UK CPI | global | 49.5% | 50.1% | [30.7%, 67.7%] | [18.2%, 78.4%] |
| UK CPI | domestic | 25.7% | 26.2% | [14.6%, 37.2%] | [4.6%, 43.1%] |
| UK CPI | unidentified | 24.7% | 21.6% | [6.8%, 43.9%] | [2.0%, 58.9%] |

Paper benchmark: identified global shocks explain roughly ~40% of UK GDP and ~50% of UK CPI variation one year after the shocks. Compare against the **mean** column above, not the renormalised table: on the paper's own definition the global share here is 34.8% of UK GDP and 49.5% of UK CPI. Both posterior bands are wide, so closeness to the paper is weak evidence.

Note on the domestic ranking: the paper's prose says UK monetary policy is the largest domestic contributor, and it publishes no FEVD table. Read approximately off its Figure 4 at one year, monetary policy explains about 20% of UK GDP (UK supply about 10%, UK demand about 9%) and about 9% of UK CPI (UK demand about 14%, UK supply about 5%). Here (posterior means, table below) monetary policy explains 10.0% of UK GDP (UK supply 19.6%, UK demand 11.6%) and 8.7% of UK CPI (UK demand 6.3%, UK supply 10.8%). The clearest open discrepancy is the monetary-policy share of UK GDP, well below the paper's; the read-offs are visual, so treat this as unresolved rather than as a known defect.

## Detailed 1-year FEVD (posterior mean, %)

Per-draw shares averaged over the accepted draws (importance-weighted). Rows sum to 100 without rescaling; this is the statistic the paper's Figure 4 plots.

| Variable | World demand | World energy | World supply | Unident. global | UK demand | UK supply | UK mon. pol. | Unident. UK |
|---|---|---|---|---|---|---|---|---|
| World GDP | 31.7 | 23.6 | 23.6 | 16.4 | 1.1 | 1.2 | 1.0 | 1.3 |
| World CPI | 44.3 | 20.5 | 6.4 | 27.2 | 0.3 | 0.4 | 0.6 | 0.4 |
| Oil price | 20.8 | 30.8 | 25.1 | 20.7 | 0.7 | 0.6 | 0.6 | 0.7 |
| Bank Rate | 24.4 | 7.7 | 6.9 | 15.3 | 15.9 | 9.3 | 10.0 | 10.4 |
| Exch. rate | 6.1 | 9.1 | 4.0 | 7.1 | 21.7 | 15.0 | 18.2 | 18.8 |
| UK CPISA | 25.5 | 17.2 | 6.9 | 16.3 | 6.3 | 10.8 | 8.7 | 8.5 |
| CPI Energy | 22.5 | 18.4 | 0.5 | 15.4 | 7.8 | 11.7 | 11.9 | 11.9 |
| UK GDP | 16.1 | 10.7 | 7.9 | 9.7 | 11.6 | 19.6 | 10.0 | 14.4 |

Figures: fig2_irf_world.png, fig3_irf_uk.png, fig4_fevd.png, fig5_shocks.png, fig6_hist_decomp.png.
