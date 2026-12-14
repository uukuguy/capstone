import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { useView } from '../src/state/view.ts';

describe('the slide on screen in a show', () => {
  it('starts at the show’s first slide, follows each turn, and clears when the show ends', () => {
    useView.setState({ current: 'ten', presenting: null, showing: null });
    useView.getState().present({ start: 'one', speaker: false, mode: 'page' });
    assert.equal(useView.getState().showing, 'one');
    useView.getState().setShowing('two');
    assert.equal(useView.getState().showing, 'two');
    // The editor's own slide stays where it was until the show ends.
    assert.equal(useView.getState().current, 'ten');
    useView.getState().present(null);
    assert.equal(useView.getState().showing, null);
    useView.getState().setShowing('three');
    assert.equal(useView.getState().showing, null, 'a turn after the show ended is ignored');
  });
});
