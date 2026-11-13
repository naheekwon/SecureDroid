"""Pinned H/R/C reference density. Inference only: no fitting or external I/O.

The density is in the original H/R/C coordinates (includes the scaler Jacobian).
JSON parameters avoid executable pickle payloads and sklearn inference drift.
"""
import json
from pathlib import Path

import numpy as np
from scipy.special import logsumexp

from graduation.core.drift_assets import content_hash

VERSION = 'hrc-gmm-atypicality-v1'
ABS_TOL = 1e-12
REL_TOL = 1e-10


class ReferenceDensity:
    def __init__(self, document):
        self.document = document
        if document.get('version') != VERSION or document.get('model_hash') != content_hash(
                {k:v for k,v in document.items() if k != 'model_hash'}):
            raise ValueError('Invalid reference density version or hash')
        p = document['parameters']
        self.center = np.asarray(p['center'], dtype=float)
        self.scale = np.asarray(p['scale'], dtype=float)
        self.means = np.asarray(p['means'], dtype=float)
        self.weights = np.asarray(p['weights'], dtype=float)
        self.covariances = np.asarray(p['covariances'], dtype=float)
        self.calibration = np.asarray(document['calibration']['scores'], dtype=float)
        k = len(self.weights)
        if (self.center.shape != (3,) or self.scale.shape != (3,) or self.means.shape != (k,3)
                or self.covariances.shape != (k,3,3) or k not in (1,2,4,8)
                or self.calibration.ndim != 1 or not len(self.calibration)
                or not all(np.isfinite(x).all() for x in (self.center,self.scale,self.means,self.weights,self.covariances,self.calibration))
                or (self.scale <= 0).any() or (self.weights <= 0).any()
                or not np.isclose(self.weights.sum(),1) or np.any(np.diff(self.calibration)<0)):
            raise ValueError('Invalid density parameters/calibration')
        try:
            self.cholesky = np.linalg.cholesky(self.covariances)
        except np.linalg.LinAlgError as e:
            raise ValueError('Non-positive covariance') from e
        self.logdet = 2*np.log(np.diagonal(self.cholesky,axis1=1,axis2=2)).sum(axis=1)

    @classmethod
    def load(cls, path):
        return cls(json.loads(Path(path).read_text(encoding='utf-8')))

    def scores(self, metrics):
        x = np.asarray(metrics, dtype=float)
        if x.ndim != 2 or x.shape[1] != 3 or not np.isfinite(x).all():
            raise ValueError('Expected finite H/R/C rows')
        z = (x-self.center)/self.scale
        terms=[]
        for w,mean,chol,logdet in zip(self.weights,self.means,self.cholesky,self.logdet):
            whitened=np.linalg.solve(chol,(z-mean).T).T
            terms.append(np.log(w)-.5*(3*np.log(2*np.pi)+logdet+(whitened**2).sum(axis=1)))
        a=-logsumexp(np.asarray(terms),axis=0)+np.log(self.scale).sum()
        if not np.isfinite(a).all():
            raise ValueError('Nonfinite log density')
        return a

    def percentile(self, a):
        if not np.isfinite(a):
            raise ValueError('Nonfinite score')
        ties=np.isclose(self.calibration,a,rtol=REL_TOL,atol=ABS_TOL)
        lower=int(((self.calibration<a)&~ties).sum()); tied=int(ties.sum()); n=len(ties)
        return {'less_count':lower,'tie_count':tied,'n':n,
                'lower':100*lower/n,'upper':100*(lower+tied)/n,
                'midrank':100*(lower+.5*tied)/n,
                'convention':'midrank; interval=[strictly_less,less_or_tied]; rtol=1e-10 atol=1e-12'}

    def state(self, metrics):
        a=float(self.scores([[metrics[m] for m in 'HRC']])[0])
        return {'A':a,'atypicality_percentile':self.percentile(a)}

    def definition(self):
        d=self.document
        return {'version':VERSION,'name':'구조 비전형성','symbol':'A',
                'adoption_status':'comparison_only_not_adopted',
                'formula':'A(x)=-log p_ref(x); x=(H,R,C); original-coordinate density including scaler Jacobian',
                'delta_formula':'delta_A=A_original-A_without_community',
                'model_hash':d['model_hash'],'asset_hash':d['asset_hash'],
                'reference_version':d['reference_version'],'split_hash':d['split_hash'],
                'calibration_count':len(self.calibration),'parameters':d['parameters'],
                'percentile_convention':'midrank with strict-less / less-or-tied interval',
                'absolute_tolerance':ABS_TOL,'relative_tolerance':REL_TOL,
                'ranking':'positive_delta_A_descending; negative_separate; tolerance_ties',
                'threshold':None,'empty_input_policy':'unsupported; all_features_removed_has_no_after_score'}


def attach_atypicality(result, assets, model):
    from graduation.core.structure_deviation import add_scores
    if 'service_score' in result or model.document['asset_hash'] != assets.to_dict()['asset_hash']:
        raise ValueError('Density asset mismatch or already versioned result')
    # Keep both prior formulas as reproducibility fields, not the primary display.
    for analysis in (result, result.get('community_analysis',{})):
        add_scores(analysis, assets.weights)
        for state in [analysis.get('before')]+[g.get('after') for g in analysis.get('groups',[])]:
            if state is not None: state.update(model.state(state['metrics']))
        for group in analysis.get('groups',[]):
            if group.get('change') is not None:
                group['change']['delta_A']=analysis['before']['A']-group['after']['A']
    result['service_score']=model.definition()
    result['service_result_version']='atypicality-result-v1'
    if 'community_analysis' in result:
        result['community_analysis']['service_ranking_basis']=model.definition()['ranking']


def validate_atypicality(result, assets, model):
    if (result.get('service_score') != model.definition()
            or result.get('service_result_version') != 'atypicality-result-v1'
            or model.document['asset_hash'] != assets.to_dict()['asset_hash']):
        raise ValueError('Density result/model mismatch')
    for analysis in (result,result.get('community_analysis',{})):
        for state in filter(None,[analysis.get('before')]+[g.get('after') for g in analysis.get('groups',[])]):
            expected=model.state(state['metrics'])
            if state.get('A') != expected['A'] or state.get('atypicality_percentile') != expected['atypicality_percentile']:
                raise ValueError('Density score/calibration mismatch')
        for g in analysis.get('groups',[]):
            if g.get('change') and g['change'].get('delta_A') != analysis['before']['A']-g['after']['A']:
                raise ValueError('Density sensitivity mismatch')
