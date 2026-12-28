#!/usr/bin/env bash
# Rebuilds every result from the raw dataset. The website does not need this; it reads the saved results/ folder.
# Takes about 2.5 hours with 4 processor cores and needs about 1 GB of disk space in work/.
set -euo pipefail
cd "$(dirname "$0")"
export OMP_NUM_THREADS=1
PY=../venv/bin/python
for seed in 0 1 2 3 4; do "$PY" -W ignore data.py --seed $seed; done
for seed in 0 1 2 3 4; do for bank in 0 1 2; do echo "--seed $seed --bank $bank"; done; done | xargs -P4 -L1 "$PY" -W ignore teachers.py
{
  for setup in 1,4,8 1,1,1 8,1,4 4,8,1; do for seed in 0 1 2 3 4; do echo "--seed $seed --delays $setup --methods equal,finshield"; done; done
  for seed in 0 1 2 3 4; do echo "--seed $seed --delays 1,4,8 --methods graph,temporal"; echo "--seed $seed --delays 1,4,8 --methods temporal_tx,no_practice"; done
  for setup in 1,4,8 1,1,1 8,1,4 4,8,1; do for seed in 0 1 2 3 4; do echo "--seed $seed --delays $setup --methods fed_et"; done; done
  for pair in liar,liar_audited small_liar,small_audited counts_eps_1,counts_eps_01 answers_tenths,answers_yes_no half_life_1,half_life_4 half_life_8; do
    for seed in 0 1 2 3 4; do echo "--seed $seed --delays 1,4,8 --methods $pair"; done; done
} | xargs -P4 -L1 "$PY" -W ignore simulate.py
"$PY" -W ignore evaluate.py
"$PY" -W ignore export.py
# the second dataset (credit cards); the file is downloaded on the first run
"$PY" -c "from second_dataset import load_cards; load_cards()"
for test in as_it_is new_fraud; do for seed in 0 1 2 3 4; do echo "--seed $seed --test $test"; done; done | xargs -P4 -L1 "$PY" -W ignore second_dataset.py
"$PY" -W ignore second_dataset.py
