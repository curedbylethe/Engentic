def request_with_retry(request):
    try:
        return request()
    except TimeoutError:
        return request()
