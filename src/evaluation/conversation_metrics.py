"""Externally labeled conversation acceptance. Missing observations stay unmeasured."""
FIELDS=('repeated_question','requirement_lost','wrong_target','duplicate_start','change_lost','false_status')
def summarize(cases):
    metrics={}
    for field in FIELDS:
        observed=[c[field] for c in cases if type(c.get(field)) is bool]
        metrics[field]={'sample_size':len(observed),'errors':sum(observed),'rate':sum(observed)/len(observed) if observed else None}
    for stage in ('understanding','execution','artifact'):
        values=[c[stage] for c in cases if type(c.get(stage)) is bool]
        metrics[stage]={'sample_size':len(values),'passed':sum(values)}
    metrics['latency']={k:[c[k] for c in cases if isinstance(c.get(k),(int,float)) and not isinstance(c[k],bool)] for k in ('reply_seconds','routing_seconds','task_seconds')}
    metrics['scope']='Only explicitly observed or externally labeled samples; unmeasured fields are never counted as zero errors.'
    return metrics
