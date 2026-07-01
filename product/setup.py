from setuptools import setup, find_packages

setup(
    name="streammind-ultra",
    version="1.0.0",
    description="Production-grade real-time AI recommendation platform",
    author="StreamMind Team",
    packages=find_packages(where="src"),
    package_dir={"": "src"},
    python_requires=">=3.10",
    install_requires=[
        "torch>=2.2.0",
        "lightgbm>=4.3.0",
        "scikit-learn>=1.4.0",
        "pandas>=2.2.0",
        "fastapi>=0.109.2",
        "pydantic>=2.6.1",
        "redis>=5.0.1",
        "faiss-cpu>=1.7.4",
        "mlflow>=2.10.0",
        "feast>=0.38.0",
        "confluent-kafka>=2.3.0",
        "sqlalchemy>=2.0.25",
        "prometheus-client>=0.19.0",
        "structlog>=24.1.0",
    ],
    extras_require={
        "dev": [
            "pytest>=8.0.0",
            "pytest-asyncio>=0.23.4",
            "pytest-cov>=4.1.0",
            "black>=24.1.1",
            "ruff>=0.2.1",
            "mypy>=1.8.0",
        ]
    },
)
