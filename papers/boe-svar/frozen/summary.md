# Replication summary

- Posterior draws: 10000; accepted identified draws: 586 (acceptance rate 5.9%); lags: 4; seed: 20260812.
- Importance-weight effective sample size (ESS): 236.8.
- Sample: 1992Q1–2025Q1 (133 quarters).
- Hyperparameters: lam = 0.2000, mu = 1.0000, theta = 1.0000.

## FEVD at the 1-year horizon (4-quarter-ahead forecast error)

Sum of the per-shock posterior medians, renormalised to 100%. This is the historical presentation and is kept for continuity, but the median of a sum is not the sum of medians -- see the posterior table below for the group share formed on each draw.

| Variable | Identified global | Identified domestic | Unidentified |
|---|---|---|---|
| UK GDP | 37.0% | 40.2% | 22.8% |
| UK CPI | 58.6% | 24.7% | 16.7% |

### Posterior of the group share (formed per draw)

The same 4-quarter-ahead shares, but summed over each group **on every accepted draw** before quantiles are taken. This is the quantity the ~40% / ~50% claim is about and it comes with a band; the point estimates differ from the table above because the median of a sum is not the sum of medians.

The **mean** column is the paper-comparable statistic: the paper's Figure 4 plots the *mean* of the decompositions and its note states the gap to 100% is the unidentified shocks, so its shares are of TOTAL forecast-error variance and are not renormalised over the identified shocks.

| Variable | Group | Mean | Median | 68% band | 90% band |
|---|---|---|---|---|---|
| UK GDP | global | 34.1% | 32.5% | [19.7%, 47.8%] | [12.4%, 65.5%] |
| UK GDP | domestic | 41.8% | 44.7% | [22.7%, 59.4%] | [11.3%, 66.5%] |
| UK GDP | unidentified | 24.1% | 20.3% | [6.6%, 42.8%] | [2.8%, 56.3%] |
| UK CPI | global | 51.3% | 53.3% | [32.9%, 68.6%] | [14.9%, 75.2%] |
| UK CPI | domestic | 26.4% | 26.4% | [14.2%, 37.7%] | [6.3%, 46.0%] |
| UK CPI | unidentified | 22.3% | 18.6% | [6.0%, 41.2%] | [1.9%, 55.0%] |

Paper benchmark: identified global shocks explain roughly ~40% of UK GDP and ~50% of UK CPI variation one year after the shocks. Compare against the **mean** column above, not the renormalised table: on the paper's own definition the global share here is 34.1% of UK GDP and 51.3% of UK CPI. Both posterior bands are wide, so closeness to the paper is weak evidence.

Note on the domestic ranking: the paper's prose says UK monetary policy is the largest domestic contributor, and it publishes no FEVD table. Read approximately off its Figure 4 at one year, monetary policy explains about 20% of UK GDP (UK supply about 10%, UK demand about 9%) and about 9% of UK CPI (UK demand about 14%, UK supply about 5%). Here (posterior means, table below) monetary policy explains 10.7% of UK GDP (UK supply 19.3%, UK demand 11.8%) and 9.0% of UK CPI (UK demand 6.9%, UK supply 10.5%). The clearest open discrepancy is the monetary-policy share of UK GDP, well below the paper's; the read-offs are visual, so treat this as unresolved rather than as a known defect.

## Detailed 1-year FEVD (posterior mean, %)

Per-draw shares averaged over the accepted draws (importance-weighted). Rows sum to 100 without rescaling; this is the statistic the paper's Figure 4 plots.

| Variable | World demand | World energy | World supply | Unident. global | UK demand | UK supply | UK mon. pol. | Unident. UK |
|---|---|---|---|---|---|---|---|---|
| World GDP | 26.8 | 21.0 | 26.5 | 21.2 | 1.0 | 1.2 | 1.1 | 1.2 |
| World CPI | 47.3 | 19.4 | 6.5 | 25.1 | 0.3 | 0.4 | 0.6 | 0.4 |
| Oil price | 22.3 | 31.2 | 22.9 | 21.0 | 0.8 | 0.7 | 0.5 | 0.6 |
| Bank Rate | 23.2 | 7.2 | 7.1 | 16.4 | 15.2 | 9.1 | 10.3 | 11.4 |
| Exch. rate | 5.9 | 10.2 | 3.9 | 8.3 | 18.1 | 17.3 | 16.4 | 19.9 |
| UK CPISA | 28.1 | 16.4 | 6.9 | 14.8 | 6.9 | 10.5 | 9.0 | 7.5 |
| CPI Energy | 24.8 | 18.5 | 0.6 | 15.2 | 8.8 | 10.2 | 10.8 | 11.3 |
| UK GDP | 14.9 | 10.8 | 8.4 | 10.1 | 11.8 | 19.3 | 10.7 | 14.1 |

Figures: fig2_irf_world.png, fig3_irf_uk.png, fig4_fevd.png, fig5_shocks.png, fig6_hist_decomp.png.
