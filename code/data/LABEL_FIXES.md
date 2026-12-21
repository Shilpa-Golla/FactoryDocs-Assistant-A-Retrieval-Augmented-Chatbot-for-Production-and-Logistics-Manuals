# Answer key corrections (test_set_final.csv), 1 Dec 2026

Found while checking retrieval misses: the search returned pages that clearly answer the question,
but they were missing from the answer key. Only pages whose text directly answers the problem were added.
Partial matches were NOT added (e.g. FP10 -> Robotiq p.133 "not waterproof", FP02 -> Robotiq p.25 "set 24 V").

| ID   | Question (short)                          | Added pages                                   | Why |
|------|-------------------------------------------|-----------------------------------------------|-----|
| FP06 | move robot back without normal power      | UR5e p.196, Service Handbook p.29             | "Movement Without Drive Power" (forced back-driving) |
| FP09 | gripper closes too slowly                 | Robotiq p.52, p.90                            | speed register; force/speed limited on the teach pendant |
| FP14 | gripper too weak for heavy parts          | Robotiq p.124                                 | "Payload and force" section |

The same corrected key is used for all methods. Results before the correction are kept for transparency.

# Answer key corrections (test_set_problem100.csv), 1 Dec 2026

All 31 misses of "smart" (and all misses of "hybrid") were checked by hand: the text of every retrieved page
was read. Pages were added only if their text directly answers the problem. Partial matches were not added.

| ID   | Question (short)                                  | Added pages                | Why |
|------|---------------------------------------------------|----------------------------|-----|
| QP14 | robot should never reach outside the table        | UR5e p.138                 | safety plane example (same section as p.133-134) |
| QP48 | open/close the gripper from the pendant to test   | Robotiq p.97               | Gripper Toolbar section (same section as p.96, 99) |
| RP12 | anyone can change the safety settings             | UR5e p.121                 | "Safety Settings are password protected ... once a password is set" |
| RP17 | robot first drives to a start position on play    | UR5e p.23                  | "Move into position ... Automove to the start position" |
| RP32 | program should open the gripper at the right time | Robotiq p.107              | Gripper Node section (Open / Close in the node) |
| RP39 | take one joint off the robot arm                  | Service Handbook p.42, p.50| disassembling screw connection / clamp connection |

Effect (hit@5, recomputed from the saved run; the recomputation of the old key matches the reported numbers exactly):
hybrid 75% -> 77%, smart 69% -> 72%, rerank 67% -> 69%, rewrite 70% -> 73%, hyde 66% -> 69%.

# Answer key corrections (test_set_balanced.csv), 1 Dec 2026

All misses of smart, combo and rerank were checked by reading the text of every retrieved page.

| ID   | Question (short)                                   | Added pages                     | Why |
|------|----------------------------------------------------|---------------------------------|-----|
| BP02 | tool needs more current than normal                | UR5e p.100                      | tool supply current single/dual pin |
| BP15 | hold rings by opening the fingers inside them      | Robotiq p.12                    | "also allows for internal grasping" |
| BP16 | safety number in the corner of the screen changed  | UR5e p.123, p.124               | "Safety Checksum ... top right corner ... changes" |
| BP20 | check if a joint is getting too hot                | UR5e p.31                       | "Check the temperature on the log screen" |
| BR05 | change the tool output voltage to 24 V             | UR5e p.100, Robotiq p.144       | "set the internal power supply to 0V, 12V or 24V"; "24V slider in the I/O tab" |
| BR24 | replace the teach pendant cable                    | Service Handbook p.84, p.85     | steps 7-12 of 5.4.6 Replacement of Teach Pendant Cable |
| BM05 | tool connector current + gripper on wrist          | UR5e p.100                      | supply current table |
| BM08 | gripper on wrist + tool voltage 24 V               | UR5e p.100, Robotiq p.144       | as BR05 |

Scores after the correction were recomputed from the saved run (page of each chunk's first page only, so a
difference of +-1 question to a fresh run is possible).
