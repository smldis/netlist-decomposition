"""Conditional ideal channel modes on authored controls and pinned analog sources."""
from __future__ import annotations
import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys

UNIT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(UNIT/'src'))
from spice_canonical.canonical_netlist import Circuit,Device,Connection,Parameter,BlackBox
from netlist_decomposition.analysis import analyze_circuit
from netlist_decomposition.control_drivers import ChannelModel
from netlist_decomposition.library_profiles import build_sky130_profile
from netlist_decomposition.modes import mode_views
from digital_front_controls import mos
from recognition_corpus import prepare


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    checks,examples=[],{}
    def check(name,value):checks.append({'name':name,'passed':bool(value)})
    def rejects(name,action):
        try:action()
        except (ValueError,TypeError):check(name,True)
        else:check(name,False)
    def analysis(circuit,**kw):return analyze_circuit(circuit,vdd_nets=('vdd',),vss_nets=('vss',),**kw)
    cases=json.loads((UNIT/'evaluation/parallel-cases.json').read_text())['cases']
    for identifier,controls in [('parallel/sw_002_chopper_diff',('vctl','vctl_not')),
                                ('parallel/cmfb_004_output_switched_cap',('clk_phi','clk_phi_not')),
                                ('parallel/gilbert_mixer',('lop','lon'))]:
        case=next(c for c in cases if c['id']==identifier)
        circuit,source=prepare(UNIT/case['path'],case)
        check(identifier+'/source_pin',hashlib.sha256((UNIT/case['path']).read_bytes()).hexdigest()==case['expected_sha256'])
        bound=analysis(circuit)
        unproved=mode_views(bound,binary_inputs=controls)
        check(identifier+'/default_model_abstention',len(unproved.modes)==1 and len(unproved.modes[0].guard.valuations)==4 and all(c.state=='unknown' for c in unproved.modes[0].channels))
        identities={((d.black_box.cell if d.black_box else next(p.value for p in d.parameters if p.name in {'model','source_type'})),d.type) for d in circuit.devices if d.type in {'nmos','pmos'}}
        models=tuple(ChannelModel(identity,kind,'Authored conditional binary ideal-channel abstraction for this source topology; no electrical-model qualification') for identity,kind in sorted(identities))
        modes=mode_views(bound,binary_inputs=controls,channel_models=models)
        check(identifier+'/four_modes',len(modes.modes)==4)
        check(identifier+'/literal_scope_preserved',modes.circuit_sha256==bound.circuit_sha256 and bound.circuit==circuit)
        all_mos={d.name for d in circuit.devices if d.type in {'nmos','pmos'}}
        for mode in modes.modes:
            bits=mode.guard.valuations[0]; mapping=dict(zip(mode.guard.inputs,bits))
            check(identifier+'/'+str(bits)+'/all_channels', {c.device for c in mode.channels}==all_mos)
            for channel in mode.channels:
                expected=('conducting' if mapping[channel.control]==(1 if channel.kind=='nmos' else 0) else 'open') if channel.control in controls else 'unknown'
                check(identifier+'/'+str(bits)+'/'+channel.device,channel.state==expected)
            if 'chopper' in identifier:
                same=mapping['vctl']==mapping['vctl_not']
                check(identifier+'/'+str(bits)+'/overlap',any(o.kind=='multiport_overlap' for o in mode.overlaps)==same)
                sets={frozenset(c.nets) for c in mode.connections}
                expected=({frozenset(('va_p','va_n','vb_p','vb_n'))} if same else
                          {frozenset(('va_p','vb_p')),frozenset(('va_n','vb_n'))} if mapping['vctl']==1 else
                          {frozenset(('va_p','vb_n')),frozenset(('va_n','vb_p'))})
                check(identifier+'/'+str(bits)+'/exact_components',sets==expected)
            if 'cmfb' in identifier:
                check(identifier+'/'+str(bits)+'/four_caps',len(mode.capacitors)==4 and all('no_charge' in c.claim for c in mode.capacitors))
                if mapping['clk_phi']!=mapping['clk_phi_not']:
                    sense=next(c for c in mode.capacitors if c.device.casefold()=='c2')
                    expected=({'vbias','vcm'} if mapping['clk_phi']==1 else {'vcmfb','vinp'})
                    check(identifier+'/'+str(bits)+'/phase_cap_endpoints',expected<=set().union(*map(set,sense.connected_endpoints)))
            if 'gilbert' in identifier:
                check(identifier+'/'+str(bits)+'/only_steering_assumed',sum(c.state!='unknown' for c in mode.channels)==4)
                check(identifier+'/'+str(bits)+'/passive_feed_visible',all(any(a[0].casefold().startswith('rl') for a in conn.attachments) for conn in mode.connections if 'ifoutp' in conn.nets or 'ifoutn' in conn.nets))
        examples[identifier]={'source':source,'without_model':unproved.to_dict(),'authorized_conditional':modes.to_dict()}
    profile=build_sky130_profile(UNIT/'evaluation/fixtures/logic-library');inv=profile.contracts[0]
    cell=Device('INV',inv.cell,tuple(Connection(p,{'A':'enable','Y':'enable_b','VPWR':'vdd','VPB':'vdd','VGND':'vss','VNB':'vss'}[p]) for p in inv.pins),black_box=BlackBox(inv.cell,'named'))
    switch=(mos('SN','nmos','a','enable','b'),mos('SP','pmos','a','enable_b','b'))
    base=Circuit('gated',('enable','a','b','vdd','vss'),(cell,*switch))
    bound=analysis(base,library=profile.contracts,definitions=profile.definitions)
    modes=mode_views(bound,binary_inputs=('enable',))
    check('driver/qualified_exact_library',len(modes.drivers)==1 and modes.drivers[0].table==(1,0))
    check('driver/two_reachable_modes',len(modes.modes)==2 and modes.inputs==('enable',))
    for mode in modes.modes:
        bit=mode.guard.valuations[0][0]
        check('driver/complement/'+str(bit),{c.state for c in mode.channels}==({'conducting'} if bit else {'open'}))
    inconsistent=mode_views(bound,binary_inputs=('enable','enable_b'))
    check('driver/contradictory_guards_not_modes',len(inconsistent.contradictory_valuations)==2 and sum(len(m.guard.valuations) for m in inconsistent.modes)==2)
    check('driver/derived_value_retained',all(dict(m.resolved_controls[0])['enable_b']==1-dict(m.resolved_controls[0])['enable'] for m in modes.modes))
    fixed=mode_views(bound,fixed_controls={'enable':1})
    check('driver/fixed_input',not fixed.inputs and len(fixed.modes)==1 and all(c.state=='conducting' for c in fixed.modes[0].channels))
    rejects('scope/stale_analysis',lambda:mode_views(replace(bound,circuit_sha256='0'*64)))
    rejects('scope/stale_control',lambda:mode_views(bound,control_view=replace(bound.digital_front.control_view,circuit_sha256='0'*64)))
    rejects('bound/inputs',lambda:mode_views(bound,binary_inputs=('enable',),max_inputs=0))
    rejects('bound/modes',lambda:mode_views(bound,binary_inputs=('enable',),max_modes=1))
    rejects('scope/missing_net',lambda:mode_views(bound,binary_inputs=('nonexistent',)))
    rejects('scope/nonbinary',lambda:mode_views(bound,fixed_controls={'enable':True}))
    rejects('scope/rail_contradiction',lambda:mode_views(bound,fixed_controls={'vdd':0}))
    rejects('scope/rail_enumeration',lambda:mode_views(bound,binary_inputs=('vss',)))
    primitive=Circuit('primitive',('g','a','b','vdd','vss'),(mos('M','nmos','a','g','b'),))
    for label,device in (
        ('unknown_named',replace(primitive.devices[0],parameters=(Parameter('model','unknown_dmos'),))),
        ('separate_well',replace(primitive.devices[0],connections=(*primitive.devices[0].connections,Connection('nw','vdd')))),
        ('arbitrary_body',replace(primitive.devices[0],connections=tuple(replace(p,net='body_region') if p.pin=='b' else p for p in primitive.devices[0].connections))),
        ('opposite_body',replace(primitive.devices[0],connections=tuple(replace(p,net='vdd') if p.pin=='b' else p for p in primitive.devices[0].connections))),
        ('ancillary',replace(primitive.devices[0],parameters=(Parameter('technology_ancillary_roles','isolation'),))),
        ('unproved_channel',replace(primitive.devices[0],parameters=(Parameter('technology_channel_behavior','unproved'),)))):
        result=mode_views(analysis(replace(primitive,devices=(device,))),binary_inputs=('g',))
        check('unknown/'+label,len(result.modes)==1 and result.modes[0].channels[0].state=='unknown' and len(result.modes[0].guard.valuations)==2)
    vdmos=Device('DM','vdmos',(Connection('d','a'),Connection('g','g'),Connection('s','b')),parameters=(Parameter('model','VDMOS'),))
    opaque=mode_views(analysis(replace(primitive,devices=(vdmos,))),binary_inputs=('g',))
    check('unknown/vdmos_oriented_not_cmos',not opaque.modes[0].channels and 'unsupported_channel_interface:DM' in opaque.issues)
    low=replace(primitive,devices=(replace(primitive.devices[0],connections=tuple(replace(p,net='vss') if p.pin=='g' else p for p in primitive.devices[0].connections)),))
    lowresult=mode_views(analysis(low))
    check('rail/known_constant_retained',lowresult.modes[0].channels[0].state=='open' and lowresult.modes[0].channels[0].value==0)
    short=Circuit('short',('g','vdd','vss'),(mos('M','nmos','vdd','g','vss'),))
    result=mode_views(analysis(short),binary_inputs=('g',))
    check('overlap/rail_path_retained',any(o.kind=='opposing_rail_connection' for m in result.modes for o in m.overlaps))
    unknownload=Device('unknown','opaque',(Connection('p','a'),))
    result=mode_views(analysis(replace(primitive,devices=(*primitive.devices,unknownload))),binary_inputs=('g',))
    check('loading/unknown_attachment_retained',any(a[0]=='unknown' for m in result.modes for c in m.connections for a in c.attachments))
    native=replace(base,devices=(mos('IP','pmos','enable_b','enable','vdd'),mos('IN','nmos','enable_b','enable','vss'),*switch))
    native_modes=mode_views(analysis(native),binary_inputs=('enable',))
    check('driver/default_native_logic_bound',len(native_modes.drivers)==1 and len(native_modes.modes)==2 and all(c.state!='unknown' for m in native_modes.modes for c in m.channels))
    from netlist_decomposition.technology import DeviceContract, TechnologyRegistry
    from netlist_decomposition.control_drivers import conditional_rail_clamps
    from netlist_decomposition.control_effects import explain_control_effects
    registry=TechnologyRegistry('authored_explicit_cmos',tuple(DeviceContract('opaque_'+kind,'core','mos',('D','G','S'),('drain','gate','source'),'Authored reviewed channel authority',polarity='n' if kind=='nmos' else 'p',family='cmos',channel_behavior='ideal_bidirectional') for kind in ('nmos','pmos')))
    opaque=Circuit('catalog_driver',('a','bias','vdd','vss'),tuple(Device(name,'opaque_'+kind,tuple(Connection(p.upper(),n) for p,n in (('d',drain),('g',gate),('s',source)))) for name,kind,drain,gate,source in (('IP','pmos','q','a','vdd'),('IN','nmos','q','a','vss'),('CL','nmos','bias','q','vss'))))
    catalog=analysis(opaque,technology=registry)
    auto=mode_views(catalog,binary_inputs=('a',))
    check('catalog/automatic_mode_driver',len(auto.drivers)==1 and len(auto.modes)==2 and all(c.state!='unknown' for m in auto.modes for c in m.channels))
    view=catalog.logic_views[0].control_view
    check('catalog/scoped_clamp_authority',len(conditional_rail_clamps(view,technology_resolution=catalog.technology_resolution).clamps)==1)
    check('catalog/no_unscoped_name_authority',not conditional_rail_clamps(view).clamps)
    check('catalog/automatic_control_effect',len(explain_control_effects(catalog).clamps)==1)
    other=replace(opaque,name='other')
    rejects('catalog/stale_authority',lambda:conditional_rail_clamps(analysis(other,technology=registry).logic_views[0].control_view,technology_resolution=catalog.technology_resolution))
    examples['qualified_library_driver']=modes.to_dict()
    report={'date':'2026-10-05','passed':sum(c['passed'] for c in checks),'total':len(checks),'checks':checks,'examples':examples,
        'source_sha256':{str(p.relative_to(UNIT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (UNIT/'src/netlist_decomposition/modes.py',UNIT/'src/netlist_decomposition/control_drivers.py',UNIT/'src/netlist_decomposition/logic.py',Path(__file__))}}
    (args.output/'evidence.json').write_text(json.dumps(report,indent=2,default=str)+'\n');print(json.dumps({k:report[k] for k in ('passed','total')}))
    if report['passed']!=report['total']:
        print(json.dumps([c for c in checks if not c['passed']],indent=2));raise SystemExit(1)
if __name__=='__main__':main()
