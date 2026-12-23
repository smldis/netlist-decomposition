"""Reviewed opaque level-transfer contracts; exact static prerequisites only."""
from __future__ import annotations
import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import subprocess
import sys
UNIT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(UNIT/'src'))
from spice_canonical.canonical_netlist import Circuit,Device,Connection,Parameter,BlackBox,from_file
from netlist_decomposition.analysis import analyze_circuit
from netlist_decomposition.domain_transfer import (TransferRequirement,LevelTransferContract,qualify_domain_transfers,
    evaluate_domain_transfer,build_sky130_transfer_contract)


def voltage(name,p,n,value):return Device(name,'vsource',(Connection('p',p),Connection('n',n)),parameters=(Parameter('dc',value),))

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--iverilog',required=True);parser.add_argument('--vvp',required=True)
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    authority='Authored complete ideal transfer operating contract for bounded interface controls; not a PDK electrical rating'
    req=(TransferRequirement('HI','LI','0.8','1.2','input_supply',authority),
         TransferRequirement('HO','LO','3','3.6','output_supply',authority),
         TransferRequirement('B','HO','0','0','body',authority),
         TransferRequirement('LO','LI','15','20','reference',authority))
    contract=LevelTransferContract('reviewed_transfer',('A','Y','HI','LI','HO','LO','B'),'A','Y','HI','LI','HO','LO',('B',),(0,1),req,True,authority)
    bindings={'A':'a','Y':'y','HI':'hi','LI':'refi','HO':'ho','LO':'refo','B':'body'}
    occurrence=Device('LS',contract.cell,tuple(Connection(p,bindings[p]) for p in contract.pins),black_box=BlackBox(contract.cell,'named'))
    sources=(voltage('VI','hi','refi','1'),voltage('VO','ho','refo','3.3'),voltage('VR','refo','refi','17'),voltage('VB','body','ho','0'))
    circuit=Circuit('floating_transfer',('a','y','hi','refi','ho','refo','body'),(occurrence,*sources))
    checks,examples,commands=[],{},[]
    def check(name,value):checks.append({'name':name,'passed':bool(value)})
    def rejects(name,action):
        try:action()
        except (ValueError,TypeError):check(name,True)
        else:check(name,False)
    def query(circuit,contract=contract):return qualify_domain_transfers(analyze_circuit(circuit,include_bias=False),library=(contract,))
    good=query(circuit);transfer,=good.transfers
    check('floating/qualified_under_authored_contract',transfer.status=='qualified' and not transfer.unresolved)
    check('floating/separate_domains',transfer.input_domain==('hi','refi') and transfer.output_domain==('ho','refo'))
    check('floating/all_independent_witnesses',{w for c in transfer.checks for w in c.observation.witnesses}=={'VI','VO','VR','VB'})
    check('floating/no_global_ground',all('0' not in (p.net for p in d.connections) for d in circuit.devices))
    for bit in (0,1):check('function/buffer/'+str(bit),evaluate_domain_transfer(transfer,bit)==bit)
    inverse=query(circuit,replace(contract,function=(1,0))).transfers[0]
    for bit in (0,1):check('function/inverter/'+str(bit),evaluate_domain_transfer(inverse,bit)==1-bit)
    for bit in (True,None,'x','z',2,-1):rejects('function/nonbinary/'+repr(bit),lambda bit=bit:evaluate_domain_transfer(transfer,bit))
    positional=replace(occurrence,connections=tuple(Connection(f'@{i}',bindings[p]) for i,p in enumerate(contract.pins,1))[::-1],black_box=BlackBox(contract.cell,'positional'))
    check('interface/scrambled_ordinal',query(replace(circuit,devices=(positional,*sources))).transfers==good.transfers)
    check('interface/generic_preserved_subcircuit',query(replace(circuit,devices=(replace(occurrence,type='subcircuit'),*sources))).transfers==good.transfers)
    for label,name,value in (('input_undervoltage','VI','0.5'),('input_negative','VI','-1'),('output_overvoltage','VO','5'),('body_offset','VB','1'),('return_offset','VR','21')):
        altered=replace(circuit,devices=tuple(replace(d,parameters=(Parameter('dc',value),)) if d.name==name else d for d in circuit.devices))
        out=query(altered).transfers[0]
        check('contradicted/'+label,out.status=='contradicted' and any(c.status=='contradicted' for c in out.checks))
        rejects('no_evaluate/'+label,lambda out=out:evaluate_domain_transfer(out,0))
    conflict=replace(circuit,devices=(*circuit.devices,voltage('VCONFLICT','hi','refi','2')))
    out=query(conflict).transfers[0]
    check('contradicted/source_component',out.status=='contradicted' and all(c.observation.status=='contradicted' for c in out.checks))
    for label,value in (('expression','{supply}'),('waveform','PULSE(0 1 0 1n 1n 1u 2u)')):
        altered=replace(circuit,devices=tuple(replace(d,parameters=(Parameter('source',value),)) if d.name=='VI' else d for d in circuit.devices))
        out=query(altered).transfers[0]
        check('unresolved/'+label,out.status=='unresolved' and any(c.observation.status=='unresolved' for c in out.checks))
        rejects('no_evaluate/'+label,lambda out=out:evaluate_domain_transfer(out,1))
    for requirement in req:
        reduced=replace(contract,requirements=tuple(r for r in req if r!=requirement))
        out=query(circuit,reduced).transfers[0]
        check('incomplete/'+requirement.purpose,out.status=='unresolved' and any(s.startswith('missing_') for s in out.unresolved))
    out=query(circuit,replace(contract,requirements_complete=False)).transfers[0]
    check('incomplete/explicit_completeness',out.status=='unresolved' and 'contract_operating_requirements_incomplete' in out.unresolved)
    missing=query(replace(circuit,devices=tuple(d for d in circuit.devices if d.name!='VR'))).transfers[0]
    check('unresolved/relative_offset_without_source',missing.status=='unresolved')
    for label,device in (
        ('contradictory_type',replace(occurrence,type='nmos')),
        ('missing_pin',replace(occurrence,connections=occurrence.connections[:-1])),
        ('empty_pin',replace(occurrence,connections=(Connection('A',''),*occurrence.connections[1:]))),
        ('duplicate_pin',replace(occurrence,connections=(*occurrence.connections,occurrence.connections[0]))),
        ('parameter_override',replace(occurrence,parameters=(Parameter('mode','1'),))),
        ('signal_short',replace(occurrence,connections=tuple(replace(p,net='a') if p.pin=='Y' else p for p in occurrence.connections))),
        ('signal_power_short',replace(occurrence,connections=tuple(replace(p,net='ho') if p.pin=='Y' else p for p in occurrence.connections)))):
        q=query(replace(circuit,devices=(device,*sources)))
        check('interface/'+label,not q.transfers and q.issues and 'LS' in q.remainder)
    fake=replace(occurrence,type=contract.cell+'_fake',black_box=None)
    check('interface/no_name_guess',not query(replace(circuit,devices=(fake,*sources))).transfers)
    for role in ('d','s','b'):
        load=Device('LOAD','nmos',(Connection(role,'y'),))
        out=query(replace(circuit,devices=(*circuit.devices,load))).transfers[0]
        check('loading/'+role,out.status=='unresolved' and ('LOAD',role,'y') in out.attachments)
    malformed=Device('LOAD','nmos',(Connection('g','y'),))
    check('loading/incomplete_mos_gate',query(replace(circuit,devices=(*circuit.devices,malformed))).transfers[0].status=='unresolved')
    gate=Device('LOAD','nmos',(Connection('d','drain'),Connection('g','y'),Connection('s','refi')))
    out=query(replace(circuit,devices=(*circuit.devices,gate))).transfers[0]
    check('loading/input_only_gate',out.status=='qualified' and ('LOAD','g','y') in out.attachments)
    floating_bodies=replace(contract,pins=(*contract.pins,'B2'),body_pins=('B','B2'),requirements=tuple(r for r in req if r.purpose!='body')+(TransferRequirement('B','B2','0','0','body',authority),))
    twin=replace(occurrence,connections=(*occurrence.connections,Connection('B2','body2')))
    body_circuit=replace(circuit,devices=(twin,*sources,voltage('VBB','body','body2','0')))
    check('incomplete/floating_body_requirement_group',query(body_circuit,floating_bodies).transfers[0].status=='unresolved')
    referenced_bodies=replace(floating_bodies,requirements=(*floating_bodies.requirements,TransferRequirement('B2','HO','0','0','body',authority)))
    check('complete/chained_body_requirements',query(body_circuit,referenced_bodies).transfers[0].status=='qualified')
    bare=analyze_circuit(circuit);rejects('scope/stale',lambda:qualify_domain_transfers(replace(bare,circuit_sha256='0'*64),library=(contract,)))
    rejects('contract/reserved_primitive',lambda:replace(contract,cell='resistor'))
    rejects('contract/reversed_limit',lambda:TransferRequirement('HI','LI','2','1','input_supply',authority))
    rejects('contract/wrong_function',lambda:replace(contract,function=(0,True)))
    rejects('contract/unknown_requirement_pin',lambda:replace(contract,requirements=(TransferRequirement('OTHER','LI','0','1','body',authority),)))
    rejects('contract/duplicate_identity',lambda:qualify_domain_transfers(bare,library=(contract,contract)))
    folder=UNIT/'evaluation/runs/2026-10-05-pipeline-expansion/digital/transfer'
    primary=build_sky130_transfer_contract(folder)
    source=from_file(folder/'sky130_fd_sc_hd__lpflow_lsbuf_lh_isowell_tap_1.spice',spice_format='eldo')
    definition=next(c for c in source.subcircuits if c.name==primary.cell)
    check('primary/pinned_physical_interface',definition.pins==primary.pins)
    named=Device('SKY',primary.cell,tuple(Connection(pin,{'A':'a','X':'y','LOWLVPWR':'hi','VGND':'refi','VPWR':'ho','VPB':'body'}[pin]) for pin in primary.pins))
    real=Circuit('primary_witness',(),(named,*sources))
    realquery=query(real,primary);known,=realquery.transfers
    check('primary/functional_interface_retained',known.function==(0,1) and known.body_bindings==(('VPB','body'),))
    check('primary/no_invented_ratings',known.status=='unresolved' and not known.checks and 'contract_operating_requirements_incomplete' in known.unresolved)
    rejects('primary/no_qualified_evaluation',lambda:evaluate_domain_transfer(known,0))
    bench='module testbench; reg A; wire X; sky130_fd_sc_hd__lpflow_lsbuf_lh_isowell_tap dut(.A(A),.X(X)); initial begin A=0; #1; $display("ROW 0 %b",X); A=1; #1; $display("ROW 1 %b",X); $finish; end endmodule\n'
    (args.output/'oracle.v').write_text(bench)
    for command in ([args.iverilog,'-g2012','-s','testbench','-o',str(args.output/'oracle.vvp'),str(folder/'sky130_fd_sc_hd__lpflow_lsbuf_lh_isowell_tap.functional.v'),str(args.output/'oracle.v')],[args.vvp,str(args.output/'oracle.vvp')]):
        run=subprocess.run(command,capture_output=True,text=True);commands.append({'argv':command,'returncode':run.returncode,'stdout':run.stdout,'stderr':run.stderr})
        check('primary/command/'+Path(command[0]).name,run.returncode==0)
        if run.returncode:raise RuntimeError(json.dumps(commands[-1]))
    rows=[line.split() for line in run.stdout.splitlines() if line.startswith('ROW ')]
    check('primary/upstream_two_rows',rows==[['ROW','0','0'],['ROW','1','1']])
    examples['authored']=good.to_dict();examples['primary']=realquery.to_dict()
    report={'date':'2026-10-05','passed':sum(c['passed'] for c in checks),'total':len(checks),'checks':checks,'examples':examples,'commands':commands,
        'scope':'Authored static domain contract qualification; primary SKY130 functional/interface witness remains electrically unresolved',
        'source_sha256':{str(p.relative_to(UNIT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (UNIT/'src/netlist_decomposition/domain_transfer.py',Path(__file__))}}
    (args.output/'evidence.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:report[k] for k in ('passed','total')}))
    if report['passed']!=report['total']:
        print(json.dumps([c for c in checks if not c['passed']],indent=2));raise SystemExit(1)
if __name__=='__main__':main()
