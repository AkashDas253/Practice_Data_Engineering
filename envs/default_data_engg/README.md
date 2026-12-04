## Default Environment

A common Python environment for data engineering, analytics, development, and experimentation.

### Python

- Python `3.12.15` (managed using mise)
- Virtual environment managed using `venv`
- Activation scripts available for PowerShell and CMD.

### Available Tools & Libraries

- **Data Processing:** Pandas, Polars, NumPy, PyArrow, DuckDB
- **Databases:** PostgreSQL (Psycopg), MongoDB (PyMongo), SQLAlchemy
- **Big Data:** PySpark (install separately when needed)
- **Data Validation:** Pandera, Pydantic
- **ETL & Configuration:** PyYAML, Python-dotenv, Requests, HTTPX
- **Visualization:** Matplotlib
- **Notebooks:** JupyterLab, IPython, ipykernel
- **Development:** Ruff, MyPy, Pytest, Coverage, Pre-commit
- **System & Monitoring:** psutil, Prometheus Client
- **Excel:** OpenPyXL

### Environment Notes

- Shared environment for reusable tools, practice, and experimentation.
- Dependencies are pinned in `requirements.txt`.
- Project-specific dependencies should remain isolated within individual project environments.

### Activation

Run the appropriate script from the environment directory:

| Shell | Script | Usage |
|---|---|---|
| PowerShell | `activate.ps1` | `.\activate.ps1` |
| CMD | `activate.cmd` | `activate.cmd` |