"""Pure disposition policy for failed multipart archive writes."""

def completion_failure_action(upload_id, completion_attempted):
    if not upload_id:
        return "NO_MULTIPART_TO_ABORT"
    if completion_attempted:
        return "RECONCILE_OBJECT_AND_MULTIPART_STATE_NO_ABORT"
    return "SAFE_TO_ABORT_PRE_COMPLETION"
