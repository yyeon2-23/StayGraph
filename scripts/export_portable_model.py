"""Export trained tensors and verify inference parity before packaging the exe."""
import json
import sys
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lotte_ax.model import RelationalRanker
from lotte_ax.portable_model import PortableRanker


def main():
    checkpoint = torch.load(ROOT/'artifacts/ranker.pt', map_location='cpu', weights_only=True)
    metadata = {key:value for key,value in checkpoint.items() if key != 'state_dict'}
    metadata['runtime'] = 'numpy_equivalent_inference'
    arrays = {key:value.detach().cpu().numpy() for key,value in checkpoint['state_dict'].items()}
    output = ROOT/'artifacts/ranker.npz'
    np.savez_compressed(output, metadata_json=np.array(json.dumps(metadata)), **arrays)
    portable = PortableRanker(output)
    original = RelationalRanker(checkpoint['hidden'])
    original.load_state_dict(checkpoint['state_dict']); original.eval()
    rng = np.random.default_rng(42)
    cases = 0; max_error = 0.
    for batch in [1,5,16]:
        for all_missing in [False,True]:
            signals = rng.random((batch,4,10),dtype=np.float32)
            context = rng.random((batch,10),dtype=np.float32)
            mask = rng.random((batch,4)) > .4
            if all_missing: mask[:] = False
            for shape in [(28,10),(batch,28,10)]:
                products = rng.random(shape,dtype=np.float32)
                with torch.no_grad():
                    expected = original(*(torch.from_numpy(value) for value in [signals,mask,context,products]))
                actual = portable.predict(signals,mask,context,products)
                for want,got in zip(expected,actual):
                    delta = float(np.max(np.abs(want.numpy()-got))); max_error = max(max_error,delta)
                    np.testing.assert_allclose(got,want.numpy(),rtol=1e-5,atol=1e-6)
                cases += 1
    report = {'passed':True,'cases':cases,'maximum_absolute_error':max_error,'weights_source':'ranker.pt','output':'ranker.npz'}
    (ROOT/'artifacts/portable-model-check.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
