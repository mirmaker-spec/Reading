# Automated test results (29/12/2026 02:47)

| ID | Test | Expected | Actual | Status |
|---|---|---|---|---|
| TC01 | No login | 401 | 401 | Pass |
| TC02 | Wrong password | 401 | 401 | Pass |
| TC03 | Teacher login | teacher | teacher | Pass |
| TC04 | Register pupil | 200 | 200 | Pass |
| TC05 | Duplicate username | 400 | 400 | Pass |
| TC06 | Short password | 400 | 400 | Pass |
| TC07 | Update profile | 200 | 200 | Pass |
| TC08 | Pupil cannot manage pupils | 403 | 403 | Pass |
| TC09 | Locked level rejected | 403 | 403 | Pass |
| TC10 | Missing answers | 400 | 400 | Pass |
| TC11 | 2 of 5 correct | 40% Rule 1 | 40% Rule 1 | Pass |
| TC12 | 3 of 5 correct | 60% Rule 2 | 60% Rule 2 | Pass |
| TC13 | 4 of 5 (boundary) | 80% Rule 3 | 80% Rule 3 | Pass |
| TC14 | 3 low attempts | 60% Rule 5 | 60% Rule 5 | Pass |
| TC15 | History recorded | 6 | 6 | Pass |
| TC16 | Logout ends session | 401 | 401 | Pass |
