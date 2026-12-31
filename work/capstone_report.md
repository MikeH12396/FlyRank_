# Capstone Report - Clustering

- **Author:** Mike Hyland
- **Lane:** Clustering
- **Repo:** https://github.com/MikeH12396/FlyRank_
- **Date:** 2026-12-31

## 0. Abstract

I tested whether pre-window page age and keyword demand can group web pages into useful content-refresh tiers on unseen sites, compared with a simple point-based rule. I used 179,399 pages across 44 anonymized FlyRank clients from `2026-04-01` to `2026-05-31` (61 days inclusive, `imp_60d > 0`). I built a transparent additive baseline (`w04`) first, then fit a `StandardScaler` and 5-cluster K-Means model on training clients only (`client_hash_id` grouped splits, seed `42`), keeping window outcome metrics strictly read-only. On the single held-out client split (`GroupShuffleSplit`, 14,238 evaluation rows across 11 unseen clients, base rate `24.01%`, cluster stability ARI `0.7647`), no tested method beat random guessing at `Precision@Top10%`: the `w04` rule scored `21.86%` (`0.91x`, ROC-AUC `0.5072`), K-Means train-risk lookup scored `20.73%` (`0.86x`, ROC-AUC `0.4592`), and K-Means tiering scored `16.65%` (`0.69x`, ROC-AUC `0.4508`) because both `C0` (`27.6%`) and `C4` (`29.6%`) exceeded the base rate while `89.2%` of test rows landed in younger clusters. Refitting across 5-fold client-grouped cross-validation (`GroupKFold`, 43 evaluated clients, mean base rate `26.62% ± 10.11%`) turned the headline positive with wide variance: `w04` reached `38.70% ± 11.54%` (`1.49x ± 0.30x`, ROC-AUC `0.5893 ± 0.0682`), K-Means tiering matched it at the top of the queue with `39.30% ± 12.38%` (`1.50x ± 0.27x`, ROC-AUC `0.5758 ± 0.0530`), and the train-risk lookup scored `37.89% ± 12.46%` (`1.45x ± 0.28x`, ROC-AUC `0.5662 ± 0.0423`). Capping the global top-20 shortlist at 2 pages per client raised site coverage from 3 clients to 11 (`3.7x`), giving FlyRank editors a fairer, directional triage queue rather than an automated edit trigger.

## 1. Problem framing

Editorial teams have limited hours to review large content libraries. They need a shortlist of which pages to check first for a refresh.

- **Unit of analysis:** One content page per client over the window (`client_hash_id`, `content_hash_id`).
- **Output:** Five ordered cluster tiers (`C0` to `C4`), a `w04` baseline score (`0-100`) with reason codes, out-of-fold cluster risk (`cluster_oof_risk`), and a client-capped editorial playbook (`work/outputs/capstone_action_playbook.csv`).
- **Human action:** An editor checks top-ranked pages in the CMS, verifies whether each page is outdated or overlapping another page, and decides whether to refresh, consolidate, or leave it alone.
- **Cost of a wrong call:** False positives waste editing time on healthy pages or put page-1 rankings at risk. False negatives leave high-demand, underperforming pages buried further down the results.
- **Why I used data and ML here:** In `w04_baseline_score.ipynb`, my hand-written rule concentrated the top 10 on one client (`client_fef1a8f436438636`, reported there as 9 of 10 spots, 3 clicks across 21,583 impressions, positions `30.4` to `61.9`). In this notebook's top-20 check, uncapped `w04` put `16` of `20` spots (`80%`) on one client across just `3` unique clients. I used clustering to test whether natural age-and-demand segments appear across the library and hold up on unseen sites.

## 2. Data safety

- **Data source and tables:** Pulled via DuckDB from `hf://datasets/FlyRank/internship-warehouse` and saved to `sample_date_range.csv`. The extraction query aggregates `fact_content_daily_performance` (`fact_daily`) by `(client_hash_id, content_hash_id)` and inner-joins `dim_content` on `(content_hash_id, client_hash_id)`, ordered deterministically by `client_hash_id ASC, content_hash_id ASC`. (`dim_clients` and `fact_content_query_90d` are registered in `TABLES`, though neither is used in the extraction query.) An assertion verifies zero duplicate `(client_hash_id, content_hash_id)` pairs after the join.
- **Size and window:** `179,399` rows across `44` clients covering `window_start = 2026-04-01` to `window_end = 2026-05-31` (`61` days inclusive; SQL column names retain the `60d` suffix).
- **Extraction filters and aggregations:**
  - `HAVING imp_60d > 0` excludes zero-impression pages (`0` rows in `sample_date_range.csv` have `imp_60d <= 0`).
  - `WHERE d.content_created_date < DATE '2026-04-01' - INTERVAL 1 MONTH` excludes pages created on or after `2026-03-01` and pairs with the `INNER JOIN` on `dim_content` to retain only rows with matched creation dates.
  - `avg_pos_60d` is computed as an impression-weighted average of positive daily positions: `SUM(CASE WHEN f.gsc_avg_position > 0 THEN f.gsc_avg_position * f.gsc_impressions END) / NULLIF(SUM(CASE WHEN f.gsc_avg_position > 0 THEN f.gsc_impressions END), 0)`.
- **What I deliberately excluded from modeling:**
  - **Outcome columns:** I blocked `imp_60d`, `clicks_60d`, `avg_pos_60d`, and `window_end` from `CLUSTER_FEATURES` with an assertion. I used them only for read-only evaluation after assigning clusters.
  - **Label-derived fields:** `trend_direction` and `trend_pct` are not pulled in the `capstone.ipynb` SQL query and do not appear in `CLUSTER_FEATURES`. (Check `w03_feature_leakage_check.ipynb` separately to confirm the full column exclusion log from week 3.)
  - **Baseline outputs:** I kept `baseline_score`, `reason_code`, and `action_label` out of `CLUSTER_FEATURES`.
  - **Pseudonymous IDs:** I never passed `client_hash_id` or `content_hash_id` as features. I used `client_hash_id` only for grouped splits, client concentration checks, and within-client ranking, and `content_hash_id` only for deterministic tie-breaking.
- **Missing values and dropped rows:**
  - `search_volume` (`26,524` rows, `14.8%`) and `competition` (`26,524` rows, `14.8%`) are missing on the exact same rows and filled to `0.0` via `.fillna(0.0)` when computing `uncontested_demand = (search_volume * (1.0 - competition)).clip(lower=0).fillna(0.0)`. As a result, `0` rows are dropped before clustering (all `179,399` rows appear across `C0` to `C4`).
  - `avg_pos_60d` is missing in `17,722` rows (`9.9%`). I excluded those rows only when computing the read-only `needs_refresh` evaluation label, leaving `161,677` evaluation rows (`147,439` train and `14,238` test in the single split; `43` of `44` evaluated clients overall because `client_4a18d1793d92fb84` has zero valid `avg_pos_60d` rows). Missingness was higher in training clients (`17,260` rows, `10.5%`) than in test clients (`462` rows, `3.1%`).
- **Leakage checks I ran:**
  - Assertion confirmed none of `imp_60d`, `clicks_60d`, `avg_pos_60d`, `window_end`, `needs_refresh`, `baseline_score`, `reason_code`, or `action_label` appear in `CLUSTER_FEATURES` (`PASS`).
  - Date checks returned `0` rows with `content_created_date > window_start` and `0` rows with negative `content_age_days`.
  - `StandardScaler`, K-Means centroids, and `cluster_train_risk` were fit on training clients only inside both the single split and each `GroupKFold` fold. `cluster_oof_risk` in the playbook is strictly out-of-fold.
  - Assertions confirmed zero client overlap in every train/test split and fold, and confirmed `work/outputs/capstone_action_playbook.csv` contains no row-level outcome columns (`imp_60d`, `clicks_60d`, `avg_pos_60d`, `needs_refresh`).
- **Client privacy confirmation:** Every client and content ID in `work/` is hashed (`client_hash_id`, `content_hash_id`). No client names, site URLs, addresses, or raw search queries appear in the notebook outputs, exported CSVs, or this report.

## 3. Baseline

First, I recreated the `w04` baseline (`work/notebooks/w04_baseline_score.ipynb`). It is an additive `0-100` point rule with no fitted ML weights and no outcome columns:

- **Age points (`content_age_days`):** `>= 365` = `50` pts; `181-364` = `35` pts; `91-180` = `15` pts; `0-90` = `0` pts.
- **Uncontested demand points (`search_volume * (1 - competition)`):** `> 200` = `50` pts; `> 100` = `35` pts; `> 50` = `20` pts; `<= 50` = `0` pts.
- **Tie-breaker:** Higher `uncontested_demand`, older `content_age_days`, then ascending `content_hash_id` for deterministic ordering.
- **Action mapping:** `STALE_HIGH_DEMAND` (`age >= 181`, `demand > 50`) -> `REFRESH_CONTENT`; `FRESH_HIGH_DEMAND` (`age < 181`, `demand > 50`) -> `OPTIMIZE_AND_PROMOTE`; `STALE_LOW_DEMAND` (`age >= 181`, `demand <= 50`) -> `REVIEW_OR_PRUNE`; otherwise `LOW_PRIORITY` -> `MONITOR`.
- **Boundary alignment:** The exploratory `hg_bucket` bins use right-inclusive `pd.cut` intervals `(-inf, 0]`, `(0, 50]`, `(50, 100]`, `(100, 200]`, and `(200, inf]`, matching the strict `> 50`, `> 100`, and `> 200` cutoffs in `w04` `np.select`.

**Why this is a fair comparison:** It uses the same two pre-window signals as the clustering model and gives editors one auditable rule.

**Same-split numbers (single held-out test split, `14,238` eval rows, `needs_refresh` base rate = `24.01%`):**
- ROC-AUC: `0.5072`
- PR-AUC: `0.2404`
- Precision@Top10% (`k = 1,423`): `21.86%` (`0.2186`), Lift vs base: `0.91x`

**5-fold `GroupKFold` mean ± sample std (`43` evaluated clients, mean base rate = `26.62% ± 10.11%`):**
- ROC-AUC: `0.5893 ± 0.0682`
- PR-AUC: `0.3270 ± 0.1167`
- Precision@Top10%: `38.70% ± 11.54%` (`0.3870 ± 0.1154`), Lift vs base: `1.4923x ± 0.2995`

## 4. Model / analysis

- **Method:** K-Means clustering (`N_CLUSTERS = 5`, `n_init = 10`, `random_state = 42`) with `StandardScaler` fit on training clients only. K-Means fits this lane because it creates clear, named tiers (`C0` to `C4`) and assigns unseen client pages to the nearest training centroid without refitting.
- **Cluster count selection (`table_k_selection.csv`):** I ran a silhouette scan on a `10,000`-row training sample across `k = 3` to `7`:
  - `k = 3`: silhouette `0.4475`, inertia `124,412.0`
  - `k = 4`: silhouette `0.4655`, inertia `91,700.9`
  - `k = 5`: silhouette `0.5053`, inertia `67,767.2`
  - `k = 6`: silhouette `0.5572`, inertia `46,652.8`
  - `k = 7`: silhouette `0.5693`, inertia `37,741.3`

  Although `k = 6` (`+0.0519`) and `k = 7` (`+0.0640`) achieved higher silhouette scores, I kept `k = 5` to clear `0.50` while preserving five readable editorial tiers, not because it maximized silhouette.
- **Cluster ordering:** Raw K-Means IDs are arbitrary, so I relabeled clusters `C0` to `C4` from lowest to highest mean `w04` `baseline_score` on training clients only. I also computed a training-only `cluster_train_risk` lookup inside each split (mean `needs_refresh` rate per cluster on `train_eval`, e.g., `0.407` for `C4` in the single split) and exported strictly out-of-fold `cluster_oof_risk` from the 5-fold `GroupKFold` into the playbook.
- **Exact feature list (`CLUSTER_FEATURES`):**
  - `content_age_days`: `(window_start - content_created_date).dt.days`
  - `demand_log1p`: `np.log1p(uncontested_demand.clip(lower=0))` so extreme search-volume values do not swamp smaller differences
- **What I left out on purpose:** Outcome columns (`imp_60d`, `clicks_60d`, `avg_pos_60d`), `window_end`, `client_hash_id`, `content_hash_id`, raw `search_volume` and `competition` (already combined in `uncontested_demand`), and `w04` outputs.
- **Proxy / evaluation label (one sentence):** `needs_refresh` equals `1` when a page earned zero clicks (`clicks_60d == 0`) and ranked past page 2 (`avg_pos_60d > 20`) during the window, and `0` otherwise.

## 5. Evaluation

### Single held-out split (`GroupShuffleSplit`)

- **Validation split:** `GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=42)` on `client_hash_id`. No client appears in both sets:
  - **Train:** `33` clients, `164,699` total rows (`91.8%` of all rows), `147,439` eval rows (`needs_refresh` base rate = `27.0%`).
  - **Test:** `11` clients, `14,700` total rows (`8.2%` of all rows), `14,238` eval rows (`7.9%` of all `179,399` rows; `8.8%` of `161,677` eval rows; base rate = `24.01%`).

  Even though `25%` of clients landed in test, those `11` clients skewed heavily young and small: `89.2%` of `test_eval` landed in `C0` and `C1` (vs `39.5%` in the full dataset), leaving only `98` rows (`0.7%`) in `C4`, and test rows in `C3` and `C4` both had a median age of `488` days (vs `279` and `348` days overall).
- **Cluster geometry and stability:**
  - Train silhouette (sample `<= 10,000`): `0.5053`
  - Test-assigned silhouette (sample `<= 10,000`): `0.6042`
  - Adjusted Rand Index (train-assigned labels vs fresh K-Means fit on test clients): `0.7647`
- **Model vs baseline on the same held-out test split** (`table_results.csv`; `14,238` eval rows, `needs_refresh` base rate = `24.01%`, Top 10% `k = 1,423`):

| Method | ROC-AUC | PR-AUC | Precision@Top10% | Lift vs base |
|---|---:|---:|---:|---:|
| Random (base rate) | 0.5000 | 0.2401 | 0.2401 (24.01%) | 1.00x |
| w04 Baseline rule | 0.5072 | 0.2404 | 0.2186 (21.86%) | 0.91x |
| K-Means tier (C0-C4) | 0.4508 | 0.2246 | 0.1665 (16.65%) | 0.69x |
| K-Means train-risk lookup | 0.4592 | 0.2281 | 0.2073 (20.73%) | 0.86x |

  *(Note: `ROC-AUC` and `PR-AUC` are calculated on the raw tied score columns, while `Precision@Top10%` breaks ties using `uncontested_demand` descending, `content_age_days` descending, and `content_hash_id` ascending.)*

### 5-fold client-grouped cross-validation (`GroupKFold`)

Because a single split on `44` clients can be skewed by which sites land in test, I refit `StandardScaler`, K-Means, and the cluster risk lookup across `5` non-overlapping client folds (`161,677` total evaluation rows across `43` of `44` clients; `client_4a18d1793d92fb84` in Fold 1 had zero valid `avg_pos_60d` rows and was dropped from evaluation only).

**Fold breakdown:**

| Fold | Total test clients | Eval test clients | Test eval rows | `k` (Top 10%) | Base rate |
|---:|---:|---:|---:|---:|---:|
| 1 | 6 | 5 | 34,257 | 3,425 | 0.2656 |
| 2 | 7 | 7 | 33,256 | 3,325 | 0.4283 |
| 3 | 12 | 12 | 33,661 | 3,366 | 0.2641 |
| 4 | 10 | 10 | 25,062 | 2,506 | 0.2175 |
| 5 | 9 | 9 | 35,441 | 3,544 | 0.1555 |

**Per-fold metrics:**

| Fold | Method | Base rate | ROC-AUC | PR-AUC | Precision@Top10% | Lift |
|---:|---|---:|---:|---:|---:|---:|
| 1 | w04 Baseline | 0.2656 | 0.6970 | 0.3908 | 0.4266 | 1.6064x |
| 1 | K-Means tier | 0.2656 | 0.6484 | 0.3499 | 0.4225 | 1.5910x |
| 1 | K-Means train-risk lookup | 0.2656 | 0.6174 | 0.3403 | 0.4225 | 1.5910x |
| 2 | w04 Baseline | 0.4283 | 0.5652 | 0.4747 | 0.5170 | 1.2071x |
| 2 | K-Means tier | 0.4283 | 0.5921 | 0.4902 | 0.5308 | 1.2394x |
| 2 | K-Means train-risk lookup | 0.4283 | 0.5797 | 0.4854 | 0.5308 | 1.2394x |
| 3 | w04 Baseline | 0.2641 | 0.6023 | 0.3263 | 0.3577 | 1.3545x |
| 3 | K-Means tier | 0.2641 | 0.5611 | 0.2984 | 0.4150 | 1.5717x |
| 3 | K-Means train-risk lookup | 0.2641 | 0.5564 | 0.2937 | 0.3449 | 1.3061x |
| 4 | w04 Baseline | 0.2175 | 0.5686 | 0.2783 | 0.4266 | 1.9613x |
| 4 | K-Means tier | 0.2175 | 0.5758 | 0.2875 | 0.4054 | 1.8640x |
| 4 | K-Means train-risk lookup | 0.2175 | 0.5758 | 0.2875 | 0.4054 | 1.8640x |
| 5 | w04 Baseline | 0.1555 | 0.5131 | 0.1650 | 0.2071 | 1.3322x |
| 5 | K-Means tier | 0.1555 | 0.5017 | 0.1604 | 0.1910 | 1.2287x |
| 5 | K-Means train-risk lookup | 0.1555 | 0.5017 | 0.1604 | 0.1910 | 1.2287x |

**5-fold summary (mean ± sample std, `ddof=1`):**

| Method | Base rate | ROC-AUC | PR-AUC | Precision@Top10% | Lift |
|---|---:|---:|---:|---:|---:|
| w04 Baseline | 0.2662 ± 0.1011 | 0.5893 ± 0.0682 | 0.3270 ± 0.1167 | 0.3870 ± 0.1154 | 1.4923x ± 0.2995 |
| K-Means tier | 0.2662 ± 0.1011 | 0.5758 ± 0.0530 | 0.3173 ± 0.1192 | 0.3930 ± 0.1238 | 1.4990x ± 0.2681 |
| K-Means train-risk lookup | 0.2662 ± 0.1011 | 0.5662 ± 0.0423 | 0.3135 ± 0.1170 | 0.3789 ± 0.1246 | 1.4459x ± 0.2762 |

- **Why K-Means tier edged out train-risk lookup:** On Folds 1, 2, 4, and 5, Top 10% precision and lift were identical between the two methods. Fold 3 drove virtually the entire gap: tier sorting scored `0.4150` (`1.5717x`) vs `0.3449` (`1.3061x`) for the risk lookup — a `+0.0701` precision (`+0.2656` lift) difference reflecting non-monotonic risk order across training clusters.
- **Scope note:** All folds share the same single `61`-day window, so `GroupKFold` measures cross-client variance, not future-window drift.

### Error analysis (measured checks from Section 5 of the notebook)

- **Client concentration:** In the global `w04` top 20, only `3` unique clients appeared, with the largest single client holding `16/20` slots (`80%`). Uncapped cluster ordering (`C4 -> C0`) also surfaced only `3` unique clients in the top 20. Capping at `2` rows per client expanded top-20 coverage to `11` unique clients (`3.7x`), reaching down to `global_rank` `2,805` (with `client_08a6a72ff48e62c0` and `client_3197e6291363b4db` holding 1 row each inside the cutoff). Inside individual clusters, the largest single-client shares were:
  - `C0`: `client_23a62021009f63c4` (`5,591 / 38,314`, `14.6%`)
  - `C1`: `client_62f4a7e64f5e0096` (`7,405 / 32,609`, `22.7%`)
  - `C2`: `client_3ffa76342f366962` (`18,791 / 51,213`, `36.7%`)
  - `C3`: `client_73cda7b4e4f265ea` (`11,020 / 43,008`, `25.6%`)
  - `C4`: `client_73cda7b4e4f265ea` (`4,665 / 14,255`, `32.7%`)
- **Zero or missing demand:** `90,478 / 179,399` rows (`50.4%`) have `uncontested_demand == 0`, with zero overlap across the three buckets: `26,524` missing `search_volume`/`competition`, `57,847` with `search_volume == 0`, and `6,107` with `search_volume > 0` and `competition >= 1.0`.
- **Duplicate target metadata:** Excluding null and zero `search_volume` rows, `88,843 / 95,028` rows (`93.5%`) share an identical `(client_hash_id, search_volume, competition)` combination, including `6/20` rows (`30%`) in the `w04` global top 20. In the capped top-20 playbook, `client_62f4a7e64f5e0096` holds rows 19 and 20 (`content_8726da442f3dfd75` and `content_ae725e6f1852a254`, `global_rank` `2804` and `2805`), both aged `288` days with `uncontested_demand = 26,149.0` and sorted deterministically by `content_hash_id`.
- **Already-winning pages flagged for refresh:** `1,413` of `14,103` `w04` `REFRESH_CONTENT` rows (`10.0%`) already rank at position `<= 10` with `10+` clicks over the window.
- **Per-client base-rate spread:** Across the `43 / 44` evaluated clients, `needs_refresh` ranges from `0.0%` to `100.0%` (median `16.5%`).
- **Out-of-fold playbook risk:** `capstone_action_playbook.csv` exports `cluster_oof_risk` from the 5-fold `GroupKFold`, so no client contributes to its own cluster risk average (`0.3686` to `0.4476` for the `C4` rows in the capped top 20).

## 6. Interpretation

Here are the full-dataset cluster profiles (`table_clusters.csv`) alongside single-split train and unseen test-client `needs_refresh` rates (`chart2_cluster_profiles.png`). All cluster IDs come from the training-client model, and outcome columns remain read-only:

| Cluster | Full rows (% share) | Median age (days) | Median demand | Mean w04 score | Train `needs_refresh` % | Unseen test `needs_refresh` % | Median `imp_60d` | Median `avg_pos_60d` | Plain-word profile |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| C0 | 38,314 (21.4%) | 71 | 0.0 | 4.1 | 16.6% | 27.6% (n=5,875) | 179 | 11.8 | Newest pages, zero/missing demand (39.6% with clicks) |
| C1 | 32,609 (18.2%) | 85 | 15.0 | 16.5 | 23.7% | 22.7% (n=6,820) | 294 | 11.8 | Newest pages, low demand (highest click share: 42.1%) |
| C2 | 51,213 (28.5%) | 221 | 0.0 | 32.4 | 22.4% | 14.7% (n=571) | 15 | 11.0 | Mid-age, zero/missing demand, very thin impressions (27.5% with clicks) |
| C3 | 43,008 (24.0%) | 279 | 10.0 | 40.5 | 36.3% | 15.7% (n=874) | 269 | 16.3 | Older pages, low demand (40.0% with clicks) |
| C4 | 14,255 (7.9%) | 348 | 176.8 | 77.2 | 40.7% | 29.6% (n=98) | 438 | 20.1 | Oldest pages, highest demand, deepest median rank (39.5% with clicks) |

And the full-dataset exploratory demand buckets (`table_demand_buckets.csv`):

| `hg_bucket` | Rows (% share) | Median search volume | Median `imp_60d` | Median `clicks_60d` | Median `avg_pos_60d` |
|---|---:|---:|---:|---:|---:|
| 0 (None / Missing) | 90,478 (50.4%) | 0.0 | 66.0 | 0.0 | 11.5 |
| >0-50 (Low) | 69,735 (38.9%) | 10.0 | 299.0 | 0.0 | 13.9 |
| >50-100 (Medium) | 5,987 (3.3%) | 90.0 | 370.0 | 0.0 | 15.8 |
| >100-200 (High) | 4,807 (2.7%) | 170.0 | 345.0 | 0.0 | 16.6 |
| >200 (Hidden Gems) | 8,392 (4.7%) | 590.0 | 384.0 | 0.0 | 20.0 |

- **What I saw in the clusters:** K-Means split the `179,399` pages into five readable age-and-demand tiers (`chart1_clusters_on_scale.png`). `C2` is the largest segment (`28.5%`) and `C4` is the smallest (`7.9%`). Overall, `C4` had the highest median impressions (`438`) and deepest median rank (`20.1`), while `C2` had the thinnest median impressions (`15`) and lowest share of pages with clicks (`27.5%`), yet the best median rank (`11.0`).
- **Surprises and negative results:**
  - **Single-split null vs. 5-fold modest positive:** On the skewed single split, no method beat random (`24.01%`) at `Precision@Top10%` (`w04` `21.86%`, train-risk lookup `20.73%`, K-Means tier `16.65%`). Across 5-fold `GroupKFold`, lift turned positive (`1.45x` to `1.50x`), though wide fold-to-fold variance (`std` `0.27x`–`0.30x`, base rates `15.6%` to `42.8%`) means the signal is modest and not reliable for every individual client group.
  - **U-shaped risk on unseen clients:** In `test_eval`, `needs_refresh` did not rise smoothly from `C0` to `C4`. Both ends exceeded the `24.0%` base rate (`C0` at `27.6%`, `C4` at `29.6%` on only `98` rows), while `C2` (`14.7%`) and `C3` (`15.7%`) sat well below it. Sorting `C4 -> C3 -> C2` filled the top 10% (`1,423` rows) with all `98` rows of `C4`, all `874` rows of `C3`, and `451` of `571` rows from `C2`, pulling `Precision@Top10%` down to `16.65%`. Even in the training profile, risk was slightly non-monotonic (`C2` `22.4%` vs `C1` `23.7%`).
  - **Demand plateau:** Just over half of all rows (`90,478 / 179,399`, `50.4%`) sit in `0 (None / Missing)` uncontested demand (`26,524` missing, `57,847` zero search volume, `6,107` `competition >= 1.0`). Median impressions jump `4.5x` from `66` (`0` demand) to `299` (`>0-50`), then flatten across `370`, `345`, and `384`. Median clicks are `0.0` in every bucket, while impression-weighted median position deepens from `11.5` to `20.0`.
  - **High-demand pages stuck deep:** In the `w04` top-10 check noted from `w04_baseline_score.ipynb`, low keyword `competition` (`0.05-0.16`) paired with high `search_volume` (`90,500-246,000`) still ranked between positions `30.4` and `61.9`.

## 7. Recommendation

Ranked actions for a FlyRank editor using `work/outputs/capstone_action_playbook.csv`:

1. **Cap rows per client in any shared shortlist (highest priority):** Limit a global top-20 queue to `2` pages per client (`client_rank <= 2`). In this dataset, capping expanded top-20 coverage from `3` clients to `11` (`3.7x`), reaching down to `global_rank` `2,805`. Use `client_rank` directly when working inside one client's library.
2. **Keep humans in the loop for light manual triage:** `w04` led overall ranking across 5 folds (`0.5893` ROC-AUC, `0.3270` PR-AUC), while K-Means tiering matched it at Top 10% (`1.4990x` vs `1.4923x` lift) — yet both dropped below random on the skewed single split (`0.69x` and `0.91x`). Use `w04` scores, `reason_code` labels, and out-of-fold `cluster_oof_risk` to guide manual review, not automated edits.
3. **Check last-updated dates and duplicate target metadata first:** `content_age_days` only tracks creation date, so verify CMS edit history before rewriting. When pages under one client share identical `(search_volume, competition)` values (like `content_8726da442f3dfd75` and `content_ae725e6f1852a254`), check for keyword overlap before editing both.
4. **Separate broad head terms from reachable refresh targets:** Pages stuck past position `30` on high-volume terms (`90,500+`) likely need deeper topical coverage or authority, not a simple text update.
5. **Validate forward in time before automating:** Add a last-modified CMS timestamp and retest the 5-fold `GroupKFold` findings on a later `60`-day window before relying on any automated prioritization.

**Confidence and limits:** Findings are measured on one `61`-day window with 5-fold `GroupKFold` cross-client variance measured, so confidence is directional and decision-support only. I cannot claim causal proof that refreshing a flagged page will raise clicks or rankings. Zero-impression and unindexed pages (`imp_60d == 0`) are outside the scope of this analysis.

## 8. Reproducibility

- **Notebooks (in order):**
  1. `work/notebooks/w03_feature_leakage_check.ipynb`
  2. `work/notebooks/w04_baseline_score.ipynb`
  3. `work/notebooks/capstone.ipynb` (exports `work/outputs/capstone_action_playbook.csv` and `work/outputs/artifacts/`)
- **Random seed:** `SEED = 42` for `GroupShuffleSplit`, `KMeans`, silhouette sampling, and plot sampling (`GroupKFold` is deterministic given row order and groups).
- **Commands to re-run from a fresh clone:**

```bash
git clone [https://github.com/MikeH12396/FlyRank_.git](https://github.com/MikeH12396/FlyRank_.git)
cd FlyRank_
pip install numpy pandas matplotlib scikit-learn duckdb huggingface_hub jupyter
# Set HF_TOKEN (env var or Colab Secret) for hf://datasets/FlyRank/internship-warehouse
# Or place sample_date_range.csv in the notebook working directory and skip the SQL extraction cells
jupyter nbconvert --to notebook --execute --inplace work/notebooks/capstone.ipynb
