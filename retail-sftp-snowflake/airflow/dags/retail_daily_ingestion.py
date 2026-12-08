import os
from datetime import datetime, timedelta

from airflow.sdk import dag
from docker.types import Mount
from airflow.providers.docker.operators.docker import DockerOperator

# Absolute path of this project on the HOST machine (not inside the Airflow
# container). DockerOperator asks the host's Docker to mount host paths.
HOST_PROJECT_DIR = os.environ["HOST_PROJECT_DIR"]

@dag(
    dag_id= "retail_daily_ingestion",
    description="Daily SFTP-to-Snowflake retail sales ingestion",
    start_date=datetime(2026, 1, 1),
    schedule="@daily",
    catchup=False,
    default_args={
        "owner": "data-engineering",
        "retries": 2,
        "retry_delay": timedelta(minutes=5)
    },
    tags=["retail", "sftp", "snowflake", "docker"],
)
def retail_daily_ingestion():

    ingest_sales = DockerOperator(
        task_id="ingest_daily_sales",
        image="retail-sftp-snowflake:local",
        command=["sales_{{ ds }}.csv"],
        docker_url="unix://var/run/docker.sock",
        network_mode="retail-sftp-snowflake-net",
        auto_remove="success",
        mount_tmp_dir=False,
        environment={
            "SFTP_HOST": os.environ["SFTP_HOST"],
            "SFTP_PORT": os.environ["SFTP_PORT"],
            "SFTP_PASSWORD": os.environ["SFTP_PASSWORD"],
            "SNOWFLAKE_ACCOUNT": os.environ["SNOWFLAKE_ACCOUNT"],
            "SNOWFLAKE_USER": os.environ["SNOWFLAKE_USER"],
            "SNOWFLAKE_PASSWORD": os.environ["SNOWFLAKE_PASSWORD"],
            "SNOWFLAKE_WAREHOUSE": os.environ["SNOWFLAKE_WAREHOUSE"],
            "SNOWFLAKE_DATABASE": os.environ["SNOWFLAKE_DATABASE"],
            "SNOWFLAKE_SCHEMA": os.environ["SNOWFLAKE_SCHEMA"],
            "SNOWFLAKE_ROLE": os.environ["SNOWFLAKE_ROLE"],
        },
        mounts=[
            Mount(
                source=f"{HOST_PROJECT_DIR}/config/known_hosts",
                target="/root/.ssh/known_hosts",
                type="bind",
                read_only=True,
            ),
            Mount(
                source=f"{HOST_PROJECT_DIR}/data",
                target="/app/data",
                type="bind",
            ),
        ],
    )

retail_daily_ingestion()