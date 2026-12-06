# Підсумковий звіт незалежної перевірки

Після виправлення A3 thesis preset завершив усі 340/340 jobs за **6:35**. Машина має 12 логічних ядер; використано 11 процесів. Вимірювання нижче не підганялися під reference-значення.

## A. Аудит коду та тести

| Перевірка | Статус | Доказ |
| --- | --- | --- |
| A1 | PASS | [Task і WorkerView](../../src/taskdist/model.py#L19), [побудова доступних views](../../src/taskdist/simulator.py#L115). Стратегії не мають полів actual cost/completion time; grep їх не знаходить. Тест змінює приховану вартість 8→80, перевіряє однакові рішення PROP та однакові baseline B_j=`expected_work`: [test_strategies.py](../../tests/test_strategies.py#L40). |
| A2 | PASS | E_j оновлюється разом із deque в [model.py](../../src/taskdist/model.py#L122). Інваріант після кожної події перевіряє точну суму, відсутність втрат і дублікатів у [simulator.py](../../src/taskdist/simulator.py#L231); довгий тест на 5 000 задач: [test_simulator.py](../../tests/test_simulator.py#L131). |
| A3 | PASS | Прогноз `max(0, e_cur/speed - elapsed)` — [model.py](../../src/taskdist/model.py#L52). Фактичні finish times зберігаються локально в DES — [simulator.py](../../src/taskdist/simulator.py#L83); default oracle=false. Після overrun прогноз залишку дорівнює нулю. |
| A4 | PASS | HRRN використовує `(now-arrival+estimate)/estimate` в [policies.py](../../src/taskdist/strategies/policies.py#L159). Синтетичний starvation тест гарантує обслуговування довгої задачі менш ніж за 100 одиниць: [test_strategies.py](../../tests/test_strategies.py#L222). При rho=.95, PROP run 1, найбільше очікування після warm-up: class 1 — 433.623, class 2 — 464.881, class 3 — 421.173. |
| A5 | PASS | Stealing вибирає oldest task із найзавантаженішої жертви, лише коли викрадач вільний і його локальна черга порожня; перевірка часу використовує оцінки з view: [policies.py](../../src/taskdist/strategies/policies.py#L159). Тести: [test_strategies.py](../../tests/test_strategies.py#L138) і [test_strategies.py](../../tests/test_strategies.py#L202). |
| A6 | PASS | JSQ сканує всі доступні працівники; P2C порівнює лише двох: [policies.py](../../src/taskdist/strategies/policies.py#L68), [policies.py](../../src/taskdist/strategies/policies.py#L82). Перевірка глобального мінімуму та відмінності P2C: [test_simulator.py](../../tests/test_simulator.py#L73). |
| A7 | PASS | Швидкий preset: 56 serial і 56 parallel raw-файлів побайтово ідентичні; checksum збігається між усіма стратегіями кожної групи (8 для hetero, 6 для homo). У thesis — 35 cluster/rho/run groups, розбіжностей checksum немає. Побудова jobs/process pool: [runner.py](../../src/taskdist/runner.py#L125). |

**Тести:** `uv run pytest -q` — **34 passed**; `compileall` — PASS.

## B. Аналітична перевірка

| Перевірка | Очікуване | Виміряне mean ± std | 95% CI між seeds | Відхилення | Результат |
| --- | --- | --- | --- | --- | --- |
| B1 M/G/1 FIFO | 20.4362 | 20.3687 ± 0.2366 | [20.0749, 20.6625] | 0.330% | PASS (<5%); 5 seeds × 2 млн задач. |
| B2 M/M/1 FIFO | 5.4000 | 5.3896 ± 0.0147 | [5.3713, 5.4079] | 0.193% | PASS (<3%); 5 seeds × 2 млн задач. |
| B3 Середня вартості | 5.4000 | 5.3946 ± 0.0066 | [5.3864, 5.4028] | 0.100% | PASS; 5 млн зразків, межа ±1%. |
| B3 CV² | 6.56897 | 6.52608 ± 0.06675 | [6.44320, 6.60895] | 0.653% | PASS; межа ±5%, E[c²]=220.71115. |

### B4. Закон Літтла

| Стратегія | N=30k mean abs error / 5 runs | N=30k max abs error | N=300k, 1 run | Оцінка |
| --- | --- | --- | --- | --- |
| JSQ | 0.295% | 0.677% | 0.0039% | PASS |
| P2C | 0.595% | 1.916% | 0.0068% | FAIL |
| LL-est | 0.291% | 1.061% | 0.0028% | PASS |
| PROP | 0.233% | 0.672% | 0.0016% | PASS |
| PROP_no_HRRN | 0.258% | 1.042% | 0.0025% | PASS |
| PROP_no_steal | 0.182% | 0.572% | 0.0018% | PASS |
| RR | 47.219% | 48.273% | 47.6753% | FAIL — черга нестійка, steady-state непридатний |
| RND | 43.638% | 45.635% | 47.4001% | FAIL — черга нестійка, steady-state непридатний |

Суворий загальний критерій «усі стратегії» — **FAIL**: у N=30k P2C має mean похибку 0.595%, трохи вище межі 0.5%; RR/RND мають близько 44–48% через нестійкі черги. Для інших шести стійких стратегій N=300k похибка 0.0016–0.0068%, тобто нижче межі 0.1%.

### B5. Стійкість RR/RND

RR при rho=.5 призначає рівно 1/8 потоку кожному worker; повільні worker отримують локальне навантаження 1.125. Для RND очікувана частка також 1/8. При rho=.7 локальне навантаження — 1.575; теоретична межа стійкості `rho < 0.4444`.

| Policy | Прибуття | Outstanding slow worker 7 | Outstanding slow worker 8 |
| --- | --- | --- | --- |
| RR | 5k | 71 | 106 |
| RR | 10k | 58 | 124 |
| RR | 15k | 164 | 149 |
| RR | 20k | 324 | 198 |
| RR | 25k | 357 | 177 |
| RR | 30k | 367 | 208 |
| RND | 5k | 165 | 199 |
| RND | 10k | 209 | 207 |
| RND | 15k | 318 | 279 |
| RND | 20k | 405 | 397 |
| RND | 25k | 463 | 422 |
| RND | 30k | 544 | 422 |

При homo rho=.95 outstanding RR у контрольних точках: 313, 308, 483, 419, 297, 264; RND: 397, 321, 323, 328, 218, 286. Тренду безмежного зростання на 30k трасах немає — стабільність homo якісно підтверджена.

## C. Тезові таблиці та результати

Виконано 340 jobs: hetero main, d/beta sensitivity і homo main; кожен job збережено окремим raw JSON. Зведення mean/std/95% CI: [summary.csv](./summary.csv), [runs.csv](./runs.csv), [sensitivity.csv](./sensitivity.csv). Thesis tables: [tables/](./tables/); plots: [plots/](./plots/). Усі 188 порівнянь з reference та verdict наведені нижче й у [validation.csv](./validation.csv). Підсумок: **146 reproduced / 31 qualitatively reproduced / 11 not reproduced**.

| rho | Strategy | Mean response | Std (5 runs) | 95% CI | p95 | p99 | Miss share |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0.85 | JSQ | 17.3158 | 2.8775 | [13.7429, 20.8887] | 74.0737 | 166.5859 | 17.19% |
| 0.85 | P2C | 45.9561 | 8.0305 | [35.9849, 55.9274] | 175.8483 | 333.9470 | 42.90% |
| 0.85 | LL-est | 14.1225 | 3.1033 | [10.2693, 17.9757] | 57.9409 | 107.6474 | 14.02% |
| 0.85 | PROP | 12.2610 | 1.6662 | [10.1922, 14.3298] | 46.8187 | 101.4890 | 11.08% |
| 0.85 | PROP_no_HRRN | 14.5651 | 3.1994 | [10.5925, 18.5377] | 56.5192 | 110.6726 | 15.71% |
| 0.85 | PROP_no_steal | 15.5095 | 1.7203 | [13.3734, 17.6455] | 61.0429 | 129.8866 | 14.75% |
| 0.95 | JSQ | 41.2584 | 9.6661 | [29.2564, 53.2604] | 158.1163 | 315.8016 | 39.82% |
| 0.95 | P2C | 108.4874 | 17.2569 | [87.0602, 129.9147] | 357.0051 | 584.9852 | 69.14% |
| 0.95 | LL-est | 36.0934 | 8.3094 | [25.7759, 46.4109] | 122.4932 | 182.2535 | 40.49% |
| 0.95 | PROP | 23.6991 | 3.8507 | [18.9177, 28.4804] | 87.9392 | 182.9936 | 26.70% |
| 0.95 | PROP_no_HRRN | 36.2129 | 8.0039 | [26.2747, 46.1511] | 126.5725 | 198.1571 | 40.64% |
| 0.95 | PROP_no_steal | 27.3991 | 4.1026 | [22.3050, 32.4931] | 103.1058 | 200.4918 | 31.03% |

При rho=.95 PROP швидший за JSQ на 42.6%, але за LL-est — на 34.3%; випередження обох на 40%+ не підтверджено. Без HRRN mean response гірший на 52.8% (напрямок правильний, ефект менший за ціль ~70%); без stealing гірший на 15.6% (ціль ~6%). На rho=.85 PROP mean 12.261 проти reference 14.9 (на 17.7% нижче). При rho<=.7 LL-est найкращий, але PROP не завжди близький до JSQ. Для d: монотонне покращення при rho=.85 і мінімум d=3 при rho=.95. beta<=.3 майже не змінює mean. При rho=.95 короткі задачі: class-1 p95 PROP 45.552, JSQ 149.642, відношення 3.285 (ціль ~3.5).

### Усі reference rows, таблиці 2.2–2.10

| Таблиця | Cluster | rho | Strategy | Metric | Reference | Measured | Error | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2.2 | hetero | 0.85 | JSQ | deadline_miss_share | 0.1770 | 0.1719 | 2.86% | reproduced |
| 2.2 | hetero | 0.85 | LL-est | deadline_miss_share | 0.1500 | 0.1402 | 6.55% | reproduced |
| 2.2 | hetero | 0.85 | P2C | deadline_miss_share | 0.4490 | 0.4290 | 4.45% | reproduced |
| 2.2 | hetero | 0.85 | PROP | deadline_miss_share | 0.1500 | 0.1108 | 26.15% | not reproduced |
| 2.2 | hetero | 0.85 | RND | deadline_miss_share | 0.7170 | 0.7122 | 0.67% | reproduced |
| 2.2 | hetero | 0.85 | RR | deadline_miss_share | 0.7080 | 0.6706 | 5.28% | reproduced |
| 2.2 | hetero | 0.85 | JSQ | mean_response_time | 17.7000 | 17.3158 | 2.17% | reproduced |
| 2.2 | hetero | 0.85 | LL-est | mean_response_time | 14.3000 | 14.1225 | 1.24% | reproduced |
| 2.2 | hetero | 0.85 | P2C | mean_response_time | 48.1000 | 45.9561 | 4.46% | reproduced |
| 2.2 | hetero | 0.85 | PROP | mean_response_time | 14.9000 | 12.2610 | 17.71% | not reproduced |
| 2.2 | hetero | 0.85 | RND | mean_response_time | 2932.8000 | 2765.0869 | 5.72% | reproduced |
| 2.2 | hetero | 0.85 | RR | mean_response_time | 2809.8000 | 2966.6158 | 5.58% | reproduced |
| 2.2 | hetero | 0.85 | JSQ | mean_slowdown | 11.7000 | 11.5396 | 1.37% | reproduced |
| 2.2 | hetero | 0.85 | LL-est | mean_slowdown | 8.4000 | 8.2472 | 1.82% | reproduced |
| 2.2 | hetero | 0.85 | P2C | mean_slowdown | 38.0000 | 36.1618 | 4.84% | reproduced |
| 2.2 | hetero | 0.85 | PROP | mean_slowdown | 8.9000 | 6.4111 | 27.97% | not reproduced |
| 2.2 | hetero | 0.85 | RND | mean_slowdown | 2510.1000 | 2388.4009 | 4.85% | reproduced |
| 2.2 | hetero | 0.85 | RR | mean_slowdown | 2414.3000 | 2527.0391 | 4.67% | reproduced |
| 2.2 | hetero | 0.85 | JSQ | p95_response_time | 77.1000 | 74.0737 | 3.93% | reproduced |
| 2.2 | hetero | 0.85 | LL-est | p95_response_time | 57.6000 | 57.9409 | 0.59% | reproduced |
| 2.2 | hetero | 0.85 | P2C | p95_response_time | 181.3000 | 175.8483 | 3.01% | reproduced |
| 2.2 | hetero | 0.85 | PROP | p95_response_time | 57.0000 | 46.8187 | 17.86% | qualitatively reproduced |
| 2.2 | hetero | 0.85 | RND | p95_response_time | 16169.0000 | 15599.9945 | 3.52% | reproduced |
| 2.2 | hetero | 0.85 | RR | p95_response_time | 15629.6000 | 17024.8547 | 8.93% | reproduced |
| 2.2 | hetero | 0.85 | JSQ | p99_response_time | 177.3000 | 166.5859 | 6.04% | reproduced |
| 2.2 | hetero | 0.85 | LL-est | p99_response_time | 104.8000 | 107.6474 | 2.72% | reproduced |
| 2.2 | hetero | 0.85 | P2C | p99_response_time | 354.4000 | 333.9470 | 5.77% | reproduced |
| 2.2 | hetero | 0.85 | PROP | p99_response_time | 126.1000 | 101.4890 | 19.52% | reproduced |
| 2.2 | hetero | 0.85 | RND | p99_response_time | 19270.4000 | 18409.4110 | 4.47% | reproduced |
| 2.2 | hetero | 0.85 | RR | p99_response_time | 18602.0000 | 20042.7408 | 7.75% | reproduced |
| 2.3 | hetero | 0.95 | JSQ | deadline_miss_share | 0.4840 | 0.3982 | 17.73% | reproduced |
| 2.3 | hetero | 0.95 | LL-est | deadline_miss_share | 0.4990 | 0.4049 | 18.85% | reproduced |
| 2.3 | hetero | 0.95 | P2C | deadline_miss_share | 0.7410 | 0.6914 | 6.70% | reproduced |
| 2.3 | hetero | 0.95 | PROP | deadline_miss_share | 0.3520 | 0.2670 | 24.15% | reproduced |
| 2.3 | hetero | 0.95 | RND | deadline_miss_share | 0.7830 | 0.7826 | 0.05% | reproduced |
| 2.3 | hetero | 0.95 | RR | deadline_miss_share | 0.7800 | 0.7720 | 1.03% | reproduced |
| 2.3 | hetero | 0.95 | JSQ | mean_response_time | 54.8000 | 41.2584 | 24.71% | reproduced |
| 2.3 | hetero | 0.95 | LL-est | mean_response_time | 50.1000 | 36.0934 | 27.96% | qualitatively reproduced |
| 2.3 | hetero | 0.95 | P2C | mean_response_time | 134.0000 | 108.4874 | 19.04% | reproduced |
| 2.3 | hetero | 0.95 | PROP | mean_response_time | 30.8000 | 23.6991 | 23.06% | reproduced |
| 2.3 | hetero | 0.95 | RND | mean_response_time | 3603.3000 | 3316.7192 | 7.95% | reproduced |
| 2.3 | hetero | 0.95 | RR | mean_response_time | 3486.0000 | 3336.5289 | 4.29% | reproduced |
| 2.3 | hetero | 0.95 | JSQ | mean_slowdown | 43.9000 | 32.2495 | 26.54% | qualitatively reproduced |
| 2.3 | hetero | 0.95 | LL-est | mean_slowdown | 39.0000 | 27.0409 | 30.66% | qualitatively reproduced |
| 2.3 | hetero | 0.95 | P2C | mean_slowdown | 111.9000 | 89.7420 | 19.80% | reproduced |
| 2.3 | hetero | 0.95 | PROP | mean_slowdown | 16.8000 | 12.9515 | 22.91% | reproduced |
| 2.3 | hetero | 0.95 | RND | mean_slowdown | 3087.8000 | 2860.3049 | 7.37% | reproduced |
| 2.3 | hetero | 0.95 | RR | mean_slowdown | 2996.6000 | 2871.8507 | 4.16% | reproduced |
| 2.3 | hetero | 0.95 | JSQ | p95_response_time | 204.8000 | 158.1163 | 22.79% | reproduced |
| 2.3 | hetero | 0.95 | LL-est | p95_response_time | 160.6000 | 122.4932 | 23.73% | reproduced |
| 2.3 | hetero | 0.95 | P2C | p95_response_time | 417.1000 | 357.0051 | 14.41% | reproduced |
| 2.3 | hetero | 0.95 | PROP | p95_response_time | 117.2000 | 87.9392 | 24.97% | reproduced |
| 2.3 | hetero | 0.95 | RND | p95_response_time | 17969.2000 | 17384.8170 | 3.25% | reproduced |
| 2.3 | hetero | 0.95 | RR | p95_response_time | 17434.4000 | 17658.2321 | 1.28% | reproduced |
| 2.3 | hetero | 0.95 | JSQ | p99_response_time | 371.9000 | 315.8016 | 15.08% | reproduced |
| 2.3 | hetero | 0.95 | LL-est | p99_response_time | 226.4000 | 182.2535 | 19.50% | reproduced |
| 2.3 | hetero | 0.95 | P2C | p99_response_time | 690.4000 | 584.9852 | 15.27% | reproduced |
| 2.3 | hetero | 0.95 | PROP | p99_response_time | 233.2000 | 182.9936 | 21.53% | reproduced |
| 2.3 | hetero | 0.95 | RND | p99_response_time | 21332.5000 | 21099.4877 | 1.09% | reproduced |
| 2.3 | hetero | 0.95 | RR | p99_response_time | 20704.8000 | 20644.6866 | 0.29% | reproduced |
| 2.4 | hetero | 0.50 | JSQ | mean_response_time | 6.4000 | 6.3003 | 1.56% | reproduced |
| 2.4 | hetero | 0.50 | LL-est | mean_response_time | 5.2000 | 5.1185 | 1.57% | reproduced |
| 2.4 | hetero | 0.50 | P2C | mean_response_time | 12.8000 | 12.9475 | 1.15% | reproduced |
| 2.4 | hetero | 0.50 | PROP | mean_response_time | 6.1000 | 5.2952 | 13.19% | reproduced |
| 2.4 | hetero | 0.70 | JSQ | mean_response_time | 9.3000 | 8.8939 | 4.37% | reproduced |
| 2.4 | hetero | 0.70 | LL-est | mean_response_time | 7.1000 | 6.8555 | 3.44% | reproduced |
| 2.4 | hetero | 0.70 | P2C | mean_response_time | 22.9000 | 22.9367 | 0.16% | reproduced |
| 2.4 | hetero | 0.70 | PROP | mean_response_time | 9.1000 | 7.0586 | 22.43% | qualitatively reproduced |
| 2.4 | hetero | 0.85 | JSQ | mean_response_time | 17.7000 | 17.3158 | 2.17% | reproduced |
| 2.4 | hetero | 0.85 | LL-est | mean_response_time | 14.3000 | 14.1225 | 1.24% | reproduced |
| 2.4 | hetero | 0.85 | P2C | mean_response_time | 48.1000 | 45.9561 | 4.46% | reproduced |
| 2.4 | hetero | 0.85 | PROP | mean_response_time | 14.9000 | 12.2610 | 17.71% | not reproduced |
| 2.4 | hetero | 0.95 | JSQ | mean_response_time | 54.8000 | 41.2584 | 24.71% | reproduced |
| 2.4 | hetero | 0.95 | LL-est | mean_response_time | 50.1000 | 36.0934 | 27.96% | qualitatively reproduced |
| 2.4 | hetero | 0.95 | P2C | mean_response_time | 134.0000 | 108.4874 | 19.04% | reproduced |
| 2.4 | hetero | 0.95 | PROP | mean_response_time | 30.8000 | 23.6991 | 23.06% | reproduced |
| 2.5 | hetero | 0.50 | JSQ | class_1_p95_response_time | 3.7000 | 3.6594 | 1.10% | reproduced |
| 2.5 | hetero | 0.50 | LL-est | class_1_p95_response_time | 3.6000 | 3.3505 | 6.93% | reproduced |
| 2.5 | hetero | 0.50 | P2C | class_1_p95_response_time | 41.4000 | 42.4404 | 2.51% | reproduced |
| 2.5 | hetero | 0.50 | PROP | class_1_p95_response_time | 9.9000 | 5.6109 | 43.32% | qualitatively reproduced |
| 2.5 | hetero | 0.70 | JSQ | class_1_p95_response_time | 23.2000 | 20.9407 | 9.74% | reproduced |
| 2.5 | hetero | 0.70 | LL-est | class_1_p95_response_time | 10.1000 | 9.0261 | 10.63% | reproduced |
| 2.5 | hetero | 0.70 | P2C | class_1_p95_response_time | 87.0000 | 88.9947 | 2.29% | reproduced |
| 2.5 | hetero | 0.70 | PROP | class_1_p95_response_time | 23.6000 | 12.4641 | 47.19% | not reproduced |
| 2.5 | hetero | 0.85 | JSQ | class_1_p95_response_time | 63.9000 | 62.5555 | 2.10% | reproduced |
| 2.5 | hetero | 0.85 | LL-est | class_1_p95_response_time | 44.0000 | 44.1290 | 0.29% | reproduced |
| 2.5 | hetero | 0.85 | P2C | class_1_p95_response_time | 171.7000 | 168.0761 | 2.11% | reproduced |
| 2.5 | hetero | 0.85 | PROP | class_1_p95_response_time | 38.9000 | 26.0165 | 33.12% | qualitatively reproduced |
| 2.5 | hetero | 0.95 | JSQ | class_1_p95_response_time | 198.6000 | 149.6421 | 24.65% | reproduced |
| 2.5 | hetero | 0.95 | LL-est | class_1_p95_response_time | 152.0000 | 113.0697 | 25.61% | qualitatively reproduced |
| 2.5 | hetero | 0.95 | P2C | class_1_p95_response_time | 409.8000 | 347.0434 | 15.31% | reproduced |
| 2.5 | hetero | 0.95 | PROP | class_1_p95_response_time | 57.2000 | 45.5524 | 20.36% | reproduced |
| 2.6 | hetero | 0.85 | PROP | deadline_miss_share | 0.1500 | 0.1108 | 26.15% | qualitatively reproduced |
| 2.6 | hetero | 0.85 | PROP_no_HRRN | deadline_miss_share | 0.2100 | 0.1571 | 25.17% | qualitatively reproduced |
| 2.6 | hetero | 0.85 | PROP_no_steal | deadline_miss_share | 0.1600 | 0.1475 | 7.81% | reproduced |
| 2.6 | hetero | 0.85 | PROP | mean_response_time | 14.9000 | 12.2610 | 17.71% | qualitatively reproduced |
| 2.6 | hetero | 0.85 | PROP_no_HRRN | mean_response_time | 17.5000 | 14.5651 | 16.77% | not reproduced |
| 2.6 | hetero | 0.85 | PROP_no_steal | mean_response_time | 16.0000 | 15.5095 | 3.07% | reproduced |
| 2.6 | hetero | 0.85 | PROP | mean_slowdown | 8.9000 | 6.4111 | 27.97% | not reproduced |
| 2.6 | hetero | 0.85 | PROP_no_HRRN | mean_slowdown | 12.2000 | 9.2231 | 24.40% | qualitatively reproduced |
| 2.6 | hetero | 0.85 | PROP_no_steal | mean_slowdown | 8.8000 | 8.4344 | 4.15% | reproduced |
| 2.6 | hetero | 0.85 | PROP | p95_response_time | 57.0000 | 46.8187 | 17.86% | qualitatively reproduced |
| 2.6 | hetero | 0.85 | PROP_no_HRRN | p95_response_time | 66.6000 | 56.5192 | 15.14% | not reproduced |
| 2.6 | hetero | 0.85 | PROP_no_steal | p95_response_time | 63.6000 | 61.0429 | 4.02% | reproduced |
| 2.6 | hetero | 0.85 | PROP | p99_response_time | 126.1000 | 101.4890 | 19.52% | reproduced |
| 2.6 | hetero | 0.85 | PROP_no_HRRN | p99_response_time | 130.2000 | 110.6726 | 15.00% | reproduced |
| 2.6 | hetero | 0.85 | PROP_no_steal | p99_response_time | 130.6000 | 129.8866 | 0.55% | reproduced |
| 2.7 | hetero | 0.95 | PROP | deadline_miss_share | 0.3520 | 0.2670 | 24.15% | reproduced |
| 2.7 | hetero | 0.95 | PROP_no_HRRN | deadline_miss_share | 0.5220 | 0.4064 | 22.15% | reproduced |
| 2.7 | hetero | 0.95 | PROP_no_steal | deadline_miss_share | 0.3700 | 0.3103 | 16.13% | reproduced |
| 2.7 | hetero | 0.95 | PROP | mean_response_time | 30.8000 | 23.6991 | 23.06% | reproduced |
| 2.7 | hetero | 0.95 | PROP_no_HRRN | mean_response_time | 53.0000 | 36.2129 | 31.67% | qualitatively reproduced |
| 2.7 | hetero | 0.95 | PROP_no_steal | mean_response_time | 32.8000 | 27.3991 | 16.47% | reproduced |
| 2.7 | hetero | 0.95 | PROP | mean_slowdown | 16.8000 | 12.9515 | 22.91% | reproduced |
| 2.7 | hetero | 0.95 | PROP_no_HRRN | mean_slowdown | 42.5000 | 27.8031 | 34.58% | qualitatively reproduced |
| 2.7 | hetero | 0.95 | PROP_no_steal | mean_slowdown | 17.3000 | 14.8967 | 13.89% | reproduced |
| 2.7 | hetero | 0.95 | PROP | p95_response_time | 117.2000 | 87.9392 | 24.97% | reproduced |
| 2.7 | hetero | 0.95 | PROP_no_HRRN | p95_response_time | 172.5000 | 126.5725 | 26.62% | qualitatively reproduced |
| 2.7 | hetero | 0.95 | PROP_no_steal | p95_response_time | 125.2000 | 103.1058 | 17.65% | reproduced |
| 2.7 | hetero | 0.95 | PROP | p99_response_time | 233.2000 | 182.9936 | 21.53% | reproduced |
| 2.7 | hetero | 0.95 | PROP_no_HRRN | p99_response_time | 259.7000 | 198.1571 | 23.70% | reproduced |
| 2.7 | hetero | 0.95 | PROP_no_steal | p99_response_time | 240.2000 | 200.4918 | 16.53% | reproduced |
| 2.8 | hetero | 0.85 | d=1 | deadline_miss_share | 0.2200 | 0.1554 | 29.38% | qualitatively reproduced |
| 2.8 | hetero | 0.85 | d=2 | deadline_miss_share | 0.1900 | 0.1269 | 33.22% | qualitatively reproduced |
| 2.8 | hetero | 0.85 | d=3 | deadline_miss_share | 0.1500 | 0.1114 | 25.75% | qualitatively reproduced |
| 2.8 | hetero | 0.85 | d=5 | deadline_miss_share | 0.1200 | 0.1023 | 14.75% | reproduced |
| 2.8 | hetero | 0.85 | d=8 | deadline_miss_share | 0.1100 | 0.1014 | 7.78% | reproduced |
| 2.8 | hetero | 0.85 | d=1 | mean_response_time | 19.0000 | 14.2000 | 25.26% | qualitatively reproduced |
| 2.8 | hetero | 0.85 | d=2 | mean_response_time | 17.0000 | 13.0783 | 23.07% | qualitatively reproduced |
| 2.8 | hetero | 0.85 | d=3 | mean_response_time | 14.9000 | 12.4035 | 16.76% | qualitatively reproduced |
| 2.8 | hetero | 0.85 | d=5 | mean_response_time | 13.1000 | 11.8386 | 9.63% | reproduced |
| 2.8 | hetero | 0.85 | d=8 | mean_response_time | 12.2000 | 11.5582 | 5.26% | reproduced |
| 2.8 | hetero | 0.95 | d=1 | deadline_miss_share | 0.3800 | 0.3160 | 16.83% | reproduced |
| 2.8 | hetero | 0.95 | d=2 | deadline_miss_share | 0.3600 | 0.2677 | 25.63% | qualitatively reproduced |
| 2.8 | hetero | 0.95 | d=3 | deadline_miss_share | 0.3520 | 0.2644 | 24.89% | reproduced |
| 2.8 | hetero | 0.95 | d=5 | deadline_miss_share | 0.3700 | 0.2821 | 23.76% | reproduced |
| 2.8 | hetero | 0.95 | d=8 | deadline_miss_share | 0.3800 | 0.2948 | 22.42% | reproduced |
| 2.8 | hetero | 0.95 | d=1 | mean_response_time | 33.3000 | 25.4436 | 23.59% | reproduced |
| 2.8 | hetero | 0.95 | d=2 | mean_response_time | 32.0000 | 24.0507 | 24.84% | reproduced |
| 2.8 | hetero | 0.95 | d=3 | mean_response_time | 30.8000 | 23.6859 | 23.10% | reproduced |
| 2.8 | hetero | 0.95 | d=5 | mean_response_time | 30.9000 | 23.8806 | 22.72% | reproduced |
| 2.8 | hetero | 0.95 | d=8 | mean_response_time | 31.3000 | 24.3110 | 22.33% | reproduced |
| 2.9 | hetero | 0.85 | beta=0.02 | mean_response_time | 14.8000 | 12.0844 | 18.35% | qualitatively reproduced |
| 2.9 | hetero | 0.85 | beta=0.1 | mean_response_time | 14.9000 | 12.4133 | 16.69% | not reproduced |
| 2.9 | hetero | 0.85 | beta=0.3 | mean_response_time | 14.9000 | 12.4634 | 16.35% | not reproduced |
| 2.9 | hetero | 0.85 | beta=0.7 | mean_response_time | 15.2000 | 12.6902 | 16.51% | qualitatively reproduced |
| 2.9 | hetero | 0.85 | beta=0.02 | p99_response_time | 119.0000 | 95.3271 | 19.89% | reproduced |
| 2.9 | hetero | 0.85 | beta=0.1 | p99_response_time | 126.1000 | 102.7983 | 18.48% | reproduced |
| 2.9 | hetero | 0.85 | beta=0.3 | p99_response_time | 123.3000 | 100.6797 | 18.35% | reproduced |
| 2.9 | hetero | 0.85 | beta=0.7 | p99_response_time | 123.4000 | 104.1815 | 15.57% | reproduced |
| 2.9 | hetero | 0.95 | beta=0.02 | mean_response_time | 30.9000 | 23.5450 | 23.80% | reproduced |
| 2.9 | hetero | 0.95 | beta=0.1 | mean_response_time | 30.8000 | 23.8079 | 22.70% | reproduced |
| 2.9 | hetero | 0.95 | beta=0.3 | mean_response_time | 31.2000 | 23.9214 | 23.33% | reproduced |
| 2.9 | hetero | 0.95 | beta=0.7 | mean_response_time | 32.2000 | 23.9441 | 25.64% | qualitatively reproduced |
| 2.9 | hetero | 0.95 | beta=0.02 | p99_response_time | 234.1000 | 180.4668 | 22.91% | reproduced |
| 2.9 | hetero | 0.95 | beta=0.1 | p99_response_time | 233.2000 | 176.7047 | 24.23% | reproduced |
| 2.9 | hetero | 0.95 | beta=0.3 | p99_response_time | 243.5000 | 183.2460 | 24.74% | reproduced |
| 2.9 | hetero | 0.95 | beta=0.7 | p99_response_time | 266.2000 | 186.1834 | 30.06% | qualitatively reproduced |
| utilization | hetero | 0.50 | JSQ | worker_utilization_std | 0.1080 | 0.1073 | 0.64% | reproduced |
| utilization | hetero | 0.50 | PROP | worker_utilization_std | 0.1610 | 0.1862 | 15.64% | qualitatively reproduced |
| utilization | hetero | 0.95 | JSQ | worker_utilization_std | 0.0210 | 0.0234 | 11.36% | reproduced |
| utilization | hetero | 0.95 | LL-est | worker_utilization_std | 0.0590 | 0.0680 | 15.30% | reproduced |
| utilization | hetero | 0.95 | P2C | worker_utilization_std | 0.0490 | 0.0493 | 0.59% | reproduced |
| utilization | hetero | 0.95 | PROP | worker_utilization_std | 0.0200 | 0.0446 | 122.89% | not reproduced |
| 2.10 | homo | 0.70 | JSQ | mean_response_time | 9.0000 | 9.4107 | 4.56% | reproduced |
| 2.10 | homo | 0.70 | LL-est | mean_response_time | 9.4000 | 9.6194 | 2.33% | reproduced |
| 2.10 | homo | 0.70 | P2C | mean_response_time | 16.6000 | 17.5906 | 5.97% | reproduced |
| 2.10 | homo | 0.70 | PROP | mean_response_time | 10.5000 | 9.5305 | 9.23% | reproduced |
| 2.10 | homo | 0.70 | RND | mean_response_time | 53.2000 | 59.9763 | 12.74% | reproduced |
| 2.10 | homo | 0.70 | RR | mean_response_time | 47.6000 | 50.7029 | 6.52% | reproduced |
| 2.10 | homo | 0.85 | JSQ | mean_response_time | 17.9000 | 17.5016 | 2.23% | reproduced |
| 2.10 | homo | 0.85 | LL-est | mean_response_time | 17.7000 | 17.1001 | 3.39% | reproduced |
| 2.10 | homo | 0.85 | P2C | mean_response_time | 30.2000 | 30.1715 | 0.09% | reproduced |
| 2.10 | homo | 0.85 | PROP | mean_response_time | 16.7000 | 14.8961 | 10.80% | reproduced |
| 2.10 | homo | 0.85 | RND | mean_response_time | 123.7000 | 124.9433 | 1.01% | reproduced |
| 2.10 | homo | 0.85 | RR | mean_response_time | 114.5000 | 125.7030 | 9.78% | reproduced |
| 2.10 | homo | 0.95 | JSQ | deadline_miss_share | 0.5100 | 0.4153 | 18.58% | reproduced |
| 2.10 | homo | 0.95 | LL-est | deadline_miss_share | 0.5200 | 0.4292 | 17.47% | reproduced |
| 2.10 | homo | 0.95 | P2C | deadline_miss_share | 0.6300 | 0.5662 | 10.13% | reproduced |
| 2.10 | homo | 0.95 | PROP | deadline_miss_share | 0.3800 | 0.2958 | 22.17% | reproduced |
| 2.10 | homo | 0.95 | RND | deadline_miss_share | 0.8400 | 0.8126 | 3.26% | reproduced |
| 2.10 | homo | 0.95 | RR | deadline_miss_share | 0.8300 | 0.7895 | 4.88% | reproduced |
| 2.10 | homo | 0.95 | JSQ | mean_response_time | 57.6000 | 42.4955 | 26.22% | qualitatively reproduced |
| 2.10 | homo | 0.95 | LL-est | mean_response_time | 56.8000 | 41.8205 | 26.37% | qualitatively reproduced |
| 2.10 | homo | 0.95 | P2C | mean_response_time | 75.4000 | 60.2373 | 20.11% | reproduced |
| 2.10 | homo | 0.95 | PROP | mean_response_time | 33.2000 | 26.2691 | 20.88% | reproduced |
| 2.10 | homo | 0.95 | RND | mean_response_time | 317.9000 | 245.6445 | 22.73% | reproduced |
| 2.10 | homo | 0.95 | RR | mean_response_time | 301.2000 | 246.5284 | 18.15% | reproduced |

### Контроль N=300 000, один run

Цей окремий контроль — 6 jobs (rho=.85/.95, JSQ/LL-est/PROP); це один seed і не замінює 5-run CI.

| rho | Strategy | Mean response | p95 | p99 | Deadline miss |
| --- | --- | --- | --- | --- | --- |
| 0.85 | JSQ | 15.8891 | 67.5007 | 156.5641 | 15.77% |
| 0.85 | LL-est | 12.4723 | 50.4005 | 95.7490 | 12.03% |
| 0.85 | PROP | 11.2369 | 42.1120 | 86.2282 | 9.87% |
| 0.95 | JSQ | 42.8006 | 160.6954 | 320.0071 | 42.22% |
| 0.95 | LL-est | 38.8500 | 129.2382 | 202.3003 | 43.25% |
| 0.95 | PROP | 25.2180 | 94.1951 | 192.6454 | 28.31% |

## Oracle-vs-prediction контроль

| rho | Strategy | Mean predicted | Mean oracle | Miss predicted | Miss oracle |
| --- | --- | --- | --- | --- | --- |
| 0.85 | JSQ | 17.3158 | 17.3158 | 17.19% | 17.19% |
| 0.85 | LL-est | 14.1225 | 12.7301 | 14.02% | 13.37% |
| 0.85 | PROP | 12.2610 | 10.5233 | 11.08% | 8.23% |
| 0.95 | JSQ | 41.2584 | 41.2584 | 39.82% | 39.82% |
| 0.95 | LL-est | 36.0934 | 34.5140 | 40.49% | 40.42% |
| 0.95 | PROP | 23.6991 | 20.8333 | 26.70% | 23.13% |

Oracle знижує mean для LL-est на 9.9% при rho=.85 і 4.4% при .95; для PROP — на 14.2% і 12.1%. JSQ не змінюється. Для LL-est і PROP вимірювання predicted ближчі до thesis reference за mean і miss%; для JSQ режими рівні. Тому контроль не свідчить, що thesis tables потребували справжнього залишку часу.

## Профілювання та швидкодія

До виправлення доступний попередній профіль: найгарячіше місце — `numpy.isclose` (7.056 s cumulative), а list-операції на початку черги давали квадратичне зростання. Їх замінено скалярним порівнянням і deque. Після A3 профіль PROP (rho=.95, 30k): 7.07 s під cProfile; `worker_views` 3.23 s cumulative, `WorkerState.view` 2.76 s. Snapshot надає лише потрібні метадані, а E_j оновлюється інкрементально.

Часи нижче — один `Simulator.run`, 30 000 задач. Другий стовпець — замір після deque/cache, але до A3; останній — після A3.

| rho | Strategy | Before queue optimization (s) | After queue optimization / pre-A3 (s) | After A3 (s) |
| --- | --- | --- | --- | --- |
| 0.85 | RR | 0.420 | 0.426 | 1.821 |
| 0.85 | RND | 0.863 | 0.868 | 2.376 |
| 0.85 | JSQ | 5.066 | 0.962 | 2.650 |
| 0.85 | P2C | 2.311 | 1.057 | 2.654 |
| 0.85 | LL-est | 5.326 | 0.990 | 2.602 |
| 0.85 | PROP | 4.754 | 1.668 | 3.724 |
| 0.85 | PROP_no_HRRN | 3.569 | 1.336 | 3.322 |
| 0.85 | PROP_no_steal | 4.844 | 1.655 | 3.582 |
| 0.95 | RR | 0.435 | 0.421 | 1.810 |
| 0.95 | RND | 0.907 | 0.886 | 2.470 |
| 0.95 | JSQ | 5.346 | 0.970 | 2.541 |
| 0.95 | P2C | 2.444 | 1.084 | 2.660 |
| 0.95 | LL-est | 5.564 | 0.997 | 2.517 |
| 0.95 | PROP | 6.360 | 1.659 | 3.841 |
| 0.95 | PROP_no_HRRN | 3.437 | 1.263 | 3.183 |
| 0.95 | PROP_no_steal | 6.547 | 1.666 | 3.571 |

Початкова оцінка thesis run до запуску була 3.21 хв; фактичний wall-clock — 6:35. Оновлена оцінка за post-A3 таймінгами — 6.07 хв (serial CPU estimate 20.00 хв), отже повний прогін вклався у 10-хвилинний ліміт.

## Зміни й обмеження

- Додано immutable WorkerView та приватні DES finish times; oracle доступний лише для окремого контролю, thesis jobs мають `oracle_remaining=false`.
- Worker-free рішення повертається як QueueSelection; мутувати внутрішні черги може лише симулятор. Live asyncio узгоджено з API.
- Додані leakage, debug-invariant, starvation, stealing та JSQ/P2C тести; README/config описують overrun, коли прогнозований залишок дорівнює нулю.
- Загальний B4 формально FAIL через P2C на N=30k і нестійкі RR/RND. У C 11 значень не досягли verdict reproduced; рядки й причини видно у таблиці. Відхилення не підганяли.
- N=300k control має лише один run; live asyncio є демонстраційним режимом і чутливий до jitter event loop.

## Артефакти

- Raw thesis jobs: [raw/](./raw/); прогрес: [progress.log](./progress.log).
- Повні thesis tables: [tables/](./tables/); verdicts: [validation.csv](./validation.csv); plots: [plots/](./plots/).
- Oracle control: [oracle_control/oracle_comparison.csv](./oracle_control/oracle_comparison.csv).
- Little’s law N=300k: [little_law_300000/runs.csv](./little_law_300000/runs.csv); large-N thesis control: [large_n_300000/](./large_n_300000/).
- Sensitivity to unspecified implementation choices: [implementation_sensitivity/sensitivity.md](./implementation_sensitivity/sensitivity.md) and [sensitivity.csv](./implementation_sensitivity/sensitivity.csv).
- Cross-comparison of r_j, victim choice, HRRN, d, and beta: [implementation_sensitivity/variant_comparison.md](./implementation_sensitivity/variant_comparison.md) and [variant_comparison.csv](./implementation_sensitivity/variant_comparison.csv); 300 missing paired cross jobs: [implementation_sensitivity/rj_cross/](./implementation_sensitivity/rj_cross/).
- Історію старого прогресу не видалено: [progress_history_pre_a3.log](./progress_history_pre_a3.log).
