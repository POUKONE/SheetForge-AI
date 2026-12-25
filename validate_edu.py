import sys
sys.path.append('/usr/lib/python3/dist-packages')
from backend.tests.test_workbook_brain import *
from pathlib import Path
from backend.app.api.auth import current_user
app.dependency_overrides[current_user]=lambda:{"id":0,"email":"local"}
class Run:
    query=BrainTests.query
    client=TestClient(app)
    raw=Path(sys.argv[1]).read_bytes()
    def ask(self,q,prev=None):
        d=dict(message=q,worksheet='Tableau_de_Bord')
        if prev:
            d.update(previous_plan=json.dumps(prev['plan']),context_id=prev['context_id'])
        result=self.client.post('/api/agent/query',files={'file':('edu.xlsx',self.raw)},data=d)
        result.raise_for_status()
        assert result.json()['usage']['api_calls']==0
        return result.json()

with patch('backend.app.api.questions.requests.post',side_effect=AssertionError('unexpected model call')):
    ask=Run().ask
    for q in ["Combien d’étudiants ont échoué ?","Combien ont échoué ?", "Combien de personnes ont raté leur année ?", "Combien d’étudiants sont recalés ?"]:
        a=ask(q)
        assert a['matched']==42 and a['fallback_count']==6
        assert ask("Parmi eux, combien sont boursiers ?",a)['matched']==13
    options=ask("Combien d’étudiants n’ont pas eu la moyenne ?")['choices']
    assert ask(options[0])['matched']==42
    assert '36 moyennes sur 594' in ask(options[1])['overview'][0]
    assert '6 valeurs distinctes' in ask("Quelles sont les filières ?")['overview'][0]
    assert '0.5452' in ask("Quel est le lien entre Note_CC et Note_Finale ?")['overview'][0]
    assert len(ask("Somme et moyenne de Frais_Scolarite par Filiere")['overview'])>=8
    print("Education OK")
