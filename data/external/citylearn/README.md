# CityLearn data directory

Run this command from the project root to prepare the default dataset:

```powershell
uv run python scripts/prepare_citylearn_dataset.py
```

The backend reads `data/external/citylearn/baeda_3dem` by default.
Large CityLearn CSV files are kept out of source control.
