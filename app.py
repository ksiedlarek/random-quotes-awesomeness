import os
import logging
from google.cloud import bigquery
from flask import Flask, render_template

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import ConsoleSpanExporter, SimpleSpanProcessor
from opentelemetry.exporter.cloud_trace import CloudTraceSpanExporter
from opentelemetry.trace import Status, StatusCode
from opentelemetry.instrumentation.flask import FlaskInstrumentor

# Cloud Logging
import google.cloud.logging
client = google.cloud.logging.Client()
client.setup_logging()

# Set up OpenTelemetry tracer
provider = TracerProvider()
processor = SimpleSpanProcessor(CloudTraceSpanExporter())
provider.add_span_processor(processor)
trace.set_tracer_provider(provider)

app = Flask(__name__)
FlaskInstrumentor().instrument_app(app)

# Initialize BigQuery client
bigquery_client = bigquery.Client()

# Get project ID from environment variables
project_id = os.environ.get('GCP_PROJECT')

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

num_quotes = 0
try:
    table_ref = bigquery_client.dataset('quotes_dataset').table('quotes')
    table = bigquery_client.get_table(table_ref)
    num_quotes = table.num_rows
    logger.info(f"Cached number of quotes: {num_quotes}")
except Exception as e:
    logger.error(f"Error caching number of quotes: {e}")



@app.route('/')
def get_quote():
    tracer = trace.get_tracer(__name__)
    with tracer.start_as_current_span("get-quotes") as span:
        logger.info("Fetching a new quote...")
        try:
            if num_quotes == 0:
                raise Exception("No quotes available or failed to cache quote count.")

            # Generate a random row number
            import random
            random_row = random.randint(0, num_quotes - 1)

            # Fetch a random quote from the table
            with tracer.start_as_current_span("bigquery-query"):
                query = f"""
                    SELECT quote
                    FROM `quotes_dataset.quotes`
                    LIMIT 1 OFFSET {random_row}
                """
                query_job = bigquery_client.query(query)
                results = query_job.result()

            # Get the quote from the results
            quote = [row.quote for row in results][0]
            logger.info(f"Quote fetched: {quote}")
            span.set_status(Status(StatusCode.OK))

        except Exception as e:
            logger.error(f"Error fetching quote from BigQuery: {e}")
            span.set_attribute("error", True)
            span.record_exception(e)
            span.set_status(Status(StatusCode.ERROR, f"Error fetching quote: {e}"))
            quote = "Could not fetch a quote. Please try again later."

        return render_template('index.html', quote=quote)

if __name__ == '__main__':
    app.run(debug=True)
