# utils.py
import requests

API_URL = "https://exam.nssorg.com/StudentExam/student/all-results"


def get_exam_results():
    """
    Fetch exam results from external API
    Returns list of results 
    """
    try:
        response = requests.get(API_URL, timeout=10)
        response.raise_for_status()
        return response.json()
    except requests.RequestException as e:
        print("API ERROR:", e)
        return []