# GreenLeaf Grocers: Inventory & Sales Management
Streamlit, SQLite, pandas and plotly. Sample data (60 products, 800 sales) is created on first run.

## Run on your computer
    pip install -r requirements.txt
    streamlit run streamlit_app.py

## Deploy on Streamlit Community Cloud
1. Upload these files to the MAIN folder of a GitHub repository (not inside another folder).
2. On share.streamlit.io choose "Create app", pick the repository, branch `main`.
3. Set Main file path to `streamlit_app.py` and click Deploy.

## Use
The "View as" box in the sidebar switches between admin (Dashboard, Billing, Products, Reports) and cashier (Dashboard, Billing).

## Tests
    pip install pytest
    python -m pytest -v
