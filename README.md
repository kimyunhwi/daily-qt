# 데일리 QT

교회 지인끼리 쓰는 묵상 웹앱입니다. 매일 새벽 그날의 개역개정 본문을 가져와 모임 코드로 잠가 저장하고, 해설과 묵상 노트를 함께 보여 줍니다.

## 설치

1. GitHub에서 새 저장소를 만들고(예: `daily-qt`) 이 폴더의 파일을 모두 올립니다. `.github` 폴더도 꼭 포함해 주세요.
2. **Settings → Secrets and variables → Actions → New repository secret**
   - Name: `GROUP_CODE`
   - Secret: 지인들에게 알려 줄 모임 코드. 10자 이상, 짐작하기 어려운 말로 정합니다.
3. **Settings → Pages**에서 `Deploy from a branch`, `main`, `/ (root)`를 고르고 저장합니다.
4. **Actions → 오늘의 본문 가져오기 → Run workflow**를 눌러 첫 본문을 받습니다. 초록색 표시가 나오면 성공입니다.
5. `https://<아이디>.github.io/daily-qt/`를 열고 모임 코드를 넣습니다.

이후에는 매일 0시 23분부터 8시 23분까지 여섯 번 자동으로 실행됩니다. GitHub 사정으로 늦어질 때가 많아 새벽 일찍부터 확인하며, 이미 받은 날은 다시 요청하지 않습니다. 오전 6시가 지나도 받지 못하면 실패로 표시됩니다.

## 본문을 가져오는 방식

- 생명의삶 '오늘의 QT' 페이지에서 **개역개정 성경 본문과 본문 범위만** 가져옵니다. 제목, 소제목, 찬송, 묵상 도우미, 기도문은 저장하지 않습니다.
- 로그인 없이 공개되는 오늘과 어제 본문만, 날짜마다 한 번 요청합니다.
- 절이 하나라도 빠지면 저장하지 않습니다. 이때 앱에는 대한성서공회 링크가 나옵니다.
- 대한성서공회와 두란노의 회신을 기다리는 동안 쓰는 임시 방식입니다.

## 멈추는 방법

두란노나 대한성서공회에서 중단을 요청하면

1. **Settings → Secrets and variables → Actions → Variables**에 `PASSAGE_SOURCE`를 만들고 값을 `off`로 넣습니다.
2. `data/passages.enc.json`을 지웁니다.

앱은 계속 작동하고, 본문 자리에는 대한성서공회 링크가 나옵니다.

## 모임 코드를 바꿀 때

`GROUP_CODE`를 새 값으로 바꾸고 `data/passages.enc.json`을 지운 뒤 다시 실행합니다. 이전 본문은 사라지고 그날부터 새로 쌓입니다.

## 파일

| 파일 | 내용 |
|---|---|
| `index.html` | 앱 화면 |
| `data/schedule.json` | 날짜별 본문 범위 |
| `data/guides.json` | 해설, 낱말 풀이, 기도문 |
| `data/passages.enc.json` | 잠긴 본문 (자동 생성) |
| `scripts/fetch_passage.py` | 본문을 가져와 잠그는 코드 |

## 저작권

성경전서 개역개정 © 대한성서공회. 이 앱은 생명의삶 공식 서비스가 아닙니다.
