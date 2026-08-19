# LeetCode Algorithms Crawler

LeetCode가 사용하는 공개 GraphQL 엔드포인트(`https://leetcode.com/graphql`)를 호출해서
**Algorithms** 카테고리의 문제를 **유형(topicTags/태그)별**로 묶어 JSON/CSV로 내보내는 크롤러입니다.

> 주의: 본 스크립트는 LeetCode의 공개 웹 기능을 기반으로 한 자동 수집이며, LeetCode 이용 약관과 서비스 부하(요청 간격)를 준수해야 합니다.

## 실행

```bash
python3 crawler/leetcode_crawler.py \
  --out-dir output \
  --category-slug algorithms \
  --page-limit 100 \
  --sleep-ms 400
```

## 결과 파일

- `output/problems_flat.json`: 문제 전체(단일 리스트)
- `output/by_topic.json`: topicTags 이름별로 문제를 묶은 결과
- `output/by_topic.csv`: topicTags 이름별 요약 CSV
- `output/summary.json`: 태그별 개수 요약

