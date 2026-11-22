"""Presentation-only interpretation of task scope and evidenced recovery."""
def node_key(data, value):
    # An explicitly planned node keeps its identity, even if its name looks internal.
    if value == "__planning__" and value not in data.get("dependencies", {}) and value not in data.get("node_states", {}):
        return None
    return value

def retry_recovered(data, item):
    """Only claim a recovered retry when a matching HTTP request has succeeded."""
    if item.get("kind") != "generation" or not item.get("parent_id") or item.get("ended_at") is None:
        return False
    fields=("actor_id","subtask_id","attempt","model","provider","json_mode")
    d=item.get("data",{})
    digest=(d.get("input") or {}).get("sha256") if isinstance(d.get("input"),dict) else None
    if not digest:
        return False
    following=sorted((o for o in data.get("observations",[]) if o.get("kind")=="generation"
                      and o.get("parent_id")==item["parent_id"] and o.get("started_at",0)>=item["ended_at"]
                      and o.get("id") != item.get("id")),key=lambda o:o.get("started_at",0))
    for other in following:
        other_data=other.get("data",{})
        if any(other_data.get(k)!=d.get(k) for k in fields):
            return False
        other_input=other_data.get("input")
        if not isinstance(other_input,dict) or other_input.get("sha256")!=digest:
            return False
        if other.get("status")=="SUCCEEDED":
            return True
        if other.get("status") not in {"FAILED","INTERRUPTED","UNKNOWN"}:
            return False
    return False
