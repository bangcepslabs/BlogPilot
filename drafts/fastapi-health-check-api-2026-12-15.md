# Python FastAPI로 Health Check API 만들고 테스트하는 방법

API가 요청을 처리할 수 있는지 확인하려면 상태 확인 경로를 명시적으로 등록한다. 이 글에서는 FastAPI의 GET path operation으로 `/health` 경로를 만들고, `TestClient`와 pytest로 응답을 검증한다.

## 1. Health Check 경로 구현

`main.py` 파일에 FastAPI 앱과 상태 확인 경로를 정의한다.

```python
from fastapi import FastAPI

app = FastAPI()


@app.get("/health")
def health_check():
    return {"status": "ok"}
```

`@app.get("/health")`는 `/health` 경로의 GET 요청을 처리한다. path operation이 반환한 딕셔너리는 JSON 응답으로 변환된다.

## 2. 개발 서버에서 응답 확인

FastAPI CLI의 개발 명령으로 앱을 실행한다.

```bash
fastapi dev main.py
```

CLI가 표시하는 로컬 주소에 `/health`를 붙여 요청하고 `{"status":"ok"}` 응답을 확인한다. 이 경로는 예제에서 직접 등록한 것이며, 응답 성공만으로 데이터베이스나 외부 서비스의 상태까지 검증하지는 않는다.

## 3. TestClient로 응답 검증

`test_main.py` 파일에 다음 테스트를 작성한다.

```python
from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


def test_health_check():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
```

pytest를 실행해 테스트를 확인한다.

```bash
pytest -q
```

TestClient는 앱에 요청을 보내고 HTTP 상태 코드와 JSON 응답을 확인하는 테스트에 사용한다. FastAPI 공식 테스트 가이드는 이 방식으로 pytest에서 응답을 검증한다.

## 4. 확인 범위와 컨테이너 참고

이 예제는 `/health` 경로가 요청에 응답하는지만 확인한다. 데이터베이스 연결이나 외부 의존성의 상태가 필요하다면 해당 검사를 별도로 설계하고 테스트한다.

컨테이너로 실행할 때 FastAPI 문서는 `CMD`의 exec 형식을 사용하면 정상 종료와 lifespan 정리에 도움이 된다고 안내한다. 컨테이너의 종료 처리와 앱의 Health Check 경로는 서로 다른 확인 항목이다.

## 참고 자료

- [FastAPI First Steps](https://fastapi.tiangolo.com/tutorial/first-steps/)
- [FastAPI CLI](https://fastapi.tiangolo.com/fastapi-cli/)
- [FastAPI Testing](https://fastapi.tiangolo.com/tutorial/testing/)
- [FastAPI in Containers - Docker](https://fastapi.tiangolo.com/deployment/docker/)
