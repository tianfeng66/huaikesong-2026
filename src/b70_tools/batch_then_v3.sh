#!/usr/bin/env bash
/root/adam-data/tools/pull_batch.sh "$1" "$2" > /root/adam-data/batch_$2.log 2>&1
/root/adam-data/tools/make_v3.sh > /root/adam-data/make_v3.log 2>&1
