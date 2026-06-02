FROM continuumio/miniconda3:latest

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV DEBIAN_FRONTEND=noninteractive

WORKDIR /app

# 1️⃣ System deps
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    default-libmysqlclient-dev \
    pkg-config \
    git \
    && rm -rf /var/lib/apt/lists/*

# 2️⃣ Create conda env
RUN conda create -n crm python=3.10 -y

# 🔥 IMPORTANT: Force runtime to use this env
ENV PATH=/opt/conda/envs/crm/bin:$PATH

# 3️⃣ Install mamba
RUN conda install -n base -c conda-forge mamba -y

# 4️⃣ Install ML stack inside crm env
RUN mamba install -n crm -c conda-forge \
    dlib \
    face_recognition \
    numpy=1.24.4 \
    pillow \
    -y

# 5️⃣ Upgrade pip + fix setuptools warning
RUN pip install --upgrade pip wheel "setuptools<81"

# 6️⃣ Install models (ONLY ONCE)
RUN pip install git+https://github.com/ageitgey/face_recognition_models

# 7️⃣ Install project requirements
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 8️⃣ Copy project
COPY . .