FROM python:3.10-slim

# install procps which includes kill command
RUN apt-get update && apt-get install -y --no-install-recommends procps && rm -rf /var/lib/apt/lists/*

# Install Jupyter Notebook and required dependencies
RUN pip install --no-cache-dir jupyter jupyterlab nbconvert nbformat matplotlib numpy pandas seaborn scikit-learn scipy dill xgboost
RUN pip install --no-cache-dir torch torchvision torchaudio --extra-index-url https://download.pytorch.org/whl/cu118

# Set up a working directory
WORKDIR /workspace

# Start Jupyter Notebook Server
CMD ["jupyter", "notebook", "--ip=0.0.0.0", "--port=8888", "--allow-root", "--NotebookApp.token=''", "--NotebookApp.password=''"]