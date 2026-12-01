# Local checkpoint inventory (offline)
This is a read-only metadata inspection of the previously downloaded Lat2V teacher. It does not execute any model, export features, train a student, process vehicle data, or connect to C4/JetLink. It uses Python standard library only. It checks the exact snapshot directory name, local shard header structure, offsets, index mapping and stored byte totals. Does not verify weight payload hashes. If default cache discovery fails, provide the actual pinned snapshot folder via --snapshot. No automatic download. Prefix-based counts are evidence for research resource planning only, not a verified module split.

From repo root on Mac:
```bash
python3 tools/lat2v-student-research/inventory.py --output "$HOME/Desktop/lat2v-inventory.json"
```
If python3 is unavailable use installed python3.12. Preserve existing branch and research outputs. This is not a Lat2V distillation implementation. No actual student architecture or training delivered.
