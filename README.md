# Flood Prediction (AIS) Project

This repository contains a Flask-based flood prediction UI and a small Sentinel-2 simulator used for fetching lake/glacial-lake parameters.

Quick notes before pushing to GitHub:

- Secrets: email credentials have been moved to environment variables. Set `MAIL_USERNAME`, `MAIL_PASSWORD`, and optionally `MAIL_DEFAULT_SENDER` in your environment before running.
- Large files: model binaries in `Models/` are ignored by default. Use Git LFS if you want to track them in the remote repo.
- How to run:
  1. Install requirements (Flask, joblib, pandas, flask-mail, requests, etc.)
  2. Set environment variables (e.g. `MAIL_USERNAME`, `MAIL_PASSWORD`)
  3. Start sentinel simulator: `cd "sentinel_2 modue"; python app.py`
  4. Start main app: `python "app copy.py"`

If you want, I can add a `requirements.txt` or `pyproject.toml` next.
