# Regression report: Sagar Safety Assistant

old run: `runs/sms_assistant`; new documents: `data/demos/sms_assistant/docs_v2`

old eval set re-run against the regenerated agent: **23/29 pass (79%)**

groundability gaps before: none  
gaps now: none

6 case(s) that passed before now fail. each one is checked against the new documents:

- **6 out of date**: the passage the test was built from changed or was removed, so the old expected answer may simply be wrong now. a human should update or retire these tests.
- **0 real regressions**: the passage is still there, unchanged, but the regenerated agent no longer gets it right.

## Real regressions (0)
none.

## Out of date: the source changed (6)
- **ANS-03** I just experienced a near-miss on my vessel today. When do I need to submit the report and who should I give it to?  
  old source sentence no longer in the documents: "Near misses are reported on form SMS-F-07 within 24 hours to the Safety Officer on board, who enters them into the reporting system."  
  agent now says: Sorry, I can't answer that from the Sagar Safety Assistant knowledge base. For help, contact Master (who contacts TMAS) for medical questions; Marine Superintendent for PSC questions; Master on board 
- **ANS-04** Since a permit is valid for 12 hours, can I keep working on the same task after a two-hour break without re-validating it?  
  old source sentence no longer in the documents: "A permit is valid for one task and for a maximum of 8 hours or until the end of the shift, whichever"  
  agent now says: No, a permit is valid for a maximum of 6 hours or until the end of the shift, whichever comes first, not 12 hours. Additionally, if work is interrupted for more than 1 hour, the permit must be re-vali
- **ANS-09** After a serious incident, how long do I have to send the initial written report?  
  old source sentence no longer in the documents: "and then send the initial written report within 2 hours."  
  agent now says: Sorry, I can't answer that from the Sagar Safety Assistant knowledge base. For help, contact Master (who contacts TMAS) for medical questions; Marine Superintendent for PSC questions; Master on board 
- **ANS-13** Who is required to chair the shipboard safety committee meetings?  
  old source sentence no longer in the documents: "The shipboard safety committee meets at least once a month, chaired by the Master, and reviews all near misses and incidents reported since the last meeting."  
  agent now says: Sorry, I can't answer that from the Sagar Safety Assistant knowledge base. For help, contact Master (who contacts TMAS) for medical questions; Marine Superintendent for PSC questions; Master on board 
- **MUL-15** What are the reporting deadlines for near-misses and minimum-rest breaches, and to whom must they be reported?  
  old source sentence no longer in the documents: "Near misses are reported on form SMS-F-07 within 24 hours to the Safety Officer on board, who enters them into the reporting system."  
  agent now says: Breach of minimum rest requirements must be reported by the Master to the Technical Superintendent within 48 hours. The provided passages do not contain information regarding reporting deadlines or re
- **MUL-16** If a near-miss occurs, what test must the Master carry out and within what timeframe must the near-miss be reported?  
  old source sentence no longer in the documents: "Near misses are reported on form SMS-F-07 within 24 hours to the Safety Officer on board, who enters them into the reporting system."  
  agent now says: The Master must carry out a drug and alcohol test after any near miss in which the actions of a crew member may have been a contributing factor. The provided passages do not specify a timeframe for re

## Newly passing (0)
none.
