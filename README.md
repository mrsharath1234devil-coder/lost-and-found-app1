# KSIT Lost and Found Application (Community Project 25BCP308)

Python 3 + Flask + SQLite web portal.

    pip install flask
    python app.py            # open http://127.0.0.1:5000
    python test_app.py       # runs test cases T1-T10 of Table 5.4

Demo administrator: admin@ksit.local / admin123 (change before real use).
Roles: visitor (read-only, limited details), registered user, administrator.
Status cycle: Submitted / Pending Review -> Approved / Published -> Claim Submitted /
Verification in Progress -> Returned to Owner / Closed (or Rejected); every change is
stored in the status_history table.

## Acknowledgments

Thanks to [@Karthikramesh788-cyber](https://github.com/Karthikramesh788-cyber) and
[@khvarunshetty](https://github.com/khvarunshetty) for helping with this project.
