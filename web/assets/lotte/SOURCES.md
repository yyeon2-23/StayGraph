# 디자인 참고 리소스

확인일: 2026-11-02. 이미지의 권리는 원 저작권자에게 있습니다. 본 폴더의 사진은 사용자가 요청한 로컬 디자인 구현에 사용한 참고 자료입니다. StayGraph의 합성 상품·가격·정책과 사진 속 실제 호텔 상품은 서로 다릅니다.

## 사용자가 제공한 파일에서 추출

`얼리버드 30일 전 - 스페셜 오퍼 _ 더그랜드롯데 서울.html` 및 동명의 `_files.zip`.

참고 페이지: https://www.lottehotel.com/seoul-grand/ko

| 로컬 파일 | 용도 |
|---|---|
| `1358-1920-mai-LTSE.webp` | 메인 슬라이드 2 |
| `250818-1-1920-mai-GLOBAL.webp` | 메인 슬라이드 3 및 추천 카드 참고 이미지 |
| `250113-02-2000-mai-LTSE.webp` | 다이닝 경험 참고 이미지 |
| `180711-10-2000-fac-seoul-hotel.jpg.thumb.768.768.webp` | 휴식 경험 참고 이미지 |
| `21.webp` | 제공된 리소스의 서비스 참고 사진 |

## 공식 페이지에서 확인한 추가 이미지

- `hero-room.webp`: https://img.lottehotel.com/cms/asset/2025/02/13/15332/181026-47-2000-roo-LTSE.webp
  - 사용자가 보낸 홈페이지 스크린샷의 배경과 동일한 사진. 공식 `3박 이상 특별 요금` 페이지의 이미지 링크에서 확인.
- `premier-room.webp`: https://img.lottehotel.com/cms/asset/2025/01/31/3720/181026-8-2000-roo-LTSE.webp
  - 공식 홈페이지 Rooms & Suites의 프리미어 룸 이미지 링크에서 확인.

## 글꼴과 색상

사용자가 제공한 `fonts.min.css`의 Pretendard Variable 선언만 선택하고, 해당 선언의 공식 사이트 `/assets/fonts/ko/PretendardVariable.subset.*.woff2` 파일을 로컬 저장했습니다. `fonts.css`는 로컬 경로로 바꾼 선언입니다. 원본 CSS의 외부 폰트 import와 사용하지 않는 언어별 글꼴은 포함하지 않았습니다.

Pretendard: https://github.com/orioncactus/pretendard (SIL Open Font License 1.1, `OFL.txt` 참고).

원본 `app.Bwm7vW2n.css` 및 `chain.min.css`에서 확인한 기본 색상은 `#111`, `#444`, `#666`, `#999`, `#ddd`, `#f5f5f5`, `#fff`, `#816c5b`입니다. 앱 스타일은 별도로 구현했으며 원본 사이트의 전체 CSS·JS는 실행하지 않습니다.
