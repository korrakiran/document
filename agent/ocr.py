import os

from pypdf import PdfReader

from .storage import aws, key, path


def start(job_id):
    return aws("textract").start_document_analysis(
        DocumentLocation={
            "S3Object": {"Bucket": os.environ["DOCUMENT_BUCKET"], "Name": key(job_id)}
        },
        ClientRequestToken=str(job_id),
        JobTag=str(job_id),
        FeatureTypes=["FORMS", "TABLES"],
        NotificationChannel={
            "SNSTopicArn": os.environ["TOPIC_ARN"],
            "RoleArn": os.environ["TEXTRACT_ROLE_ARN"],
        },
    )["JobId"]


def fetch(analysis_id):
    api = aws("textract")
    lines = {}
    params = {"JobId": analysis_id, "MaxResults": 1000}
    while True:
        page = api.get_document_analysis(**params)
        if page["JobStatus"] != "SUCCEEDED":
            raise ValueError("Analysis incomplete")
        for block in page["Blocks"]:
            if block["BlockType"] == "LINE":
                lines[block["Id"]] = {
                    "page": block["Page"],
                    "text": block["Text"].strip(),
                    "confidence": block.get("Confidence", 0),
                }
        if "NextToken" not in page:
            return lines
        params["NextToken"] = page["NextToken"]


def local(job_id):
    pdf = PdfReader(path(job_id))
    if pdf.is_encrypted or not 1 <= len(pdf.pages) <= 50:
        raise ValueError("Unsupported PDF")
    lines = {}
    for num, page in enumerate(pdf.pages, 1):
        for index, line in enumerate(page.extract_text().splitlines(), 1):
            if line.strip():
                lines[f"p{num}-l{index}"] = {
                    "page": num,
                    "text": line.strip(),
                    "confidence": 100,
                }
    return lines
