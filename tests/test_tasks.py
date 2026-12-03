import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

from core import DiagramError, Permit
from effects import Fragment, Outcome
from permissions import Rights, Authority
from tasks import (Task, Program, Channel, Op, Spawn, Send, Receive, Await,
                   Cancel, CheckCancel, Finish, Machine, from_json, task_from_diagram, explore)

ROOT=Path(__file__).resolve().parents[1]


def ping():
    main=Task('main',(('x','Int'),),('Text','Int'),(
        Spawn('worker',(), 'f'),Send('input',('x',)),Await('f',('status','answer')),Finish(('status','answer'))))
    worker=Task('worker',(),('Int',),(Op('const',(),('one',),1),Receive('input',('x',)),Op('add',('x','one'),('y',)),Finish(('y',))))
    return Program('main',(main,worker),(Channel('input','main','worker',('Int',)),))


def transfer():
    main=Task('main',(('name','Text'),('value','Int')),('Text','Outcome'),(
        Op('copy',('name',),('name1','name2')),
        Op('cap_alloc',('name1','value'),('r','a','allocated')),
        Op('drop',('allocated',)),
        Spawn('worker',('name2',),'f'),Send('rights',('r',)),
        Await('f',('status','r2','name3','read')),
        Op('drop',('read',)),Op('cap_release',('r2','a','name3'),('empty','auth','released')),
        # Empty Rights and Authority cannot be dropped. Return them to the host.
        Finish(('status','released','empty','auth'))))
    main=Task(main.name,main.inputs,('Text','Outcome','Rights','Authority'),main.body)
    worker=Task('worker',(('name','Text'),),('Rights','Text','Outcome'),(
        Op('copy',('name',),('n1','n2')),Receive('rights',('rights',)),
        Op('cap_read',('rights','n1'),('rights2','value')),Finish(('rights2','n2','value'))))
    return Program('main',(main,worker),(Channel('rights','main','worker',('Rights',)),))


def cancel_program(fail=False):
    parent=Task('main',(('p','Permit'),),('Text','Permit'),(
        Spawn('worker',('p',),'f'),Cancel('f'),Await('f',('status','permit')),Finish(('status','permit'))))
    child=Task('worker',(('p','Permit'),),('Permit',),(CheckCancel(('p',)),Finish(('p',),failed=fail)))
    return Program('main',(parent,child))


def enumerate_schedules(program, inputs=(), world=None):
    # Use independent fresh replay for each prefix, avoiding shared mutation.
    pending=[()]; complete=[]
    while pending:
        prefix=pending.pop(); m=Machine(program,inputs,world)
        for name in prefix: m.step(name)
        if m.ready(): pending.extend(prefix+(n,) for n in m.ready())
        else: complete.append(m)
    return complete


class TaskTyping(unittest.TestCase):
    def test_valid_program(self): self.assertEqual(ping().validate().validate().root,'main')

    def test_payload_type_mismatch(self):
        p=ping(); c=p.channels[0]
        with self.assertRaisesRegex(DiagramError,'payload signature'):
            Program(p.root,p.tasks,(Channel(c.name,c.sender,c.receiver,('Text',)),)).validate()

    def test_channel_role(self):
        p=ping(); c=p.channels[0]
        with self.assertRaisesRegex(DiagramError,'endpoint'):
            Program(p.root,p.tasks,(Channel(c.name,c.receiver,c.sender,c.payload),)).validate()

    def test_invalid_capacity(self):
        p=ping()
        for cap in (0,-1,True,1.5):
            with self.subTest(cap=cap), self.assertRaises(DiagramError):
                Program(p.root,p.tasks,(Channel('input','main','worker',('Int',),cap),)).validate()

    def test_cannot_copy_or_drop_future(self):
        p=ping(); t,w=p.tasks
        for op in ('copy','drop','id'):
            with self.assertRaisesRegex(DiagramError,'future may only'):
                Program(p.root,(Task(t.name,t.inputs,t.outputs,t.body[:1]+(Op(op,('f',),()),)+t.body[1:]),w),p.channels).validate()

    def test_must_join_child(self):
        p=ping(); t,w=p.tasks
        with self.assertRaisesRegex(DiagramError,'every live register'):
            Program(p.root,(Task('main',t.inputs,('Int',),(t.body[0],Finish(('x',)))),w),p.channels).validate()

    def test_double_send_rejected(self):
        p=ping(); t,w=p.tasks
        with self.assertRaisesRegex(DiagramError,'unavailable'):
            Program(p.root,(Task(t.name,t.inputs,t.outputs,t.body[:2]+(t.body[1],)+t.body[2:]),w),p.channels).validate()

    def test_wrong_checkpoint(self):
        p=cancel_program(); t,w=p.tasks
        with self.assertRaisesRegex(DiagramError,'every live register'):
            Program(p.root,(t,Task(w.name,w.inputs,w.outputs,(CheckCancel(()),w.body[-1])))).validate()

    def test_disconnected_task(self):
        with self.assertRaisesRegex(DiagramError,'disconnected'):
            Program('a',(Task('a',(),(),(Finish(()),)),Task('b',(),(),(Finish(()),)))).validate()

    def test_duplicate_spawn(self):
        p=ping(); t,w=p.tasks
        with self.assertRaisesRegex(DiagramError,'exactly one spawn'):
            Program(p.root,(Task(t.name,t.inputs,t.outputs,t.body[:1]+(Spawn('worker',(),'g'),)+t.body[1:]),w),p.channels).validate()

    def test_cannot_send_future(self):
        p=ping(); t,w=p.tasks
        with self.assertRaisesRegex(DiagramError,'payload signature'):
            Program(p.root,(Task(t.name,t.inputs,t.outputs,(t.body[0],Send('input',('f',)),Finish(()))),w),p.channels).validate()

    def test_forged_root_capability(self):
        t=Task('main',(('r','Rights'),),('Rights',),(Finish(('r',)),))
        with self.assertRaisesRegex(DiagramError,'unknown resource generation'):
            Machine(Program('main',(t,)),(Rights.full('x',1),))


class TaskRuntime(unittest.TestCase):
    def test_all_ping_schedules(self):
        ms=enumerate_schedules(ping(),(41,))
        self.assertGreater(len(ms),1)
        for m in ms: self.assertEqual(m.result(),('ok',('ok',42)))

    def test_permission_transfer_every_schedule(self):
        ms=enumerate_schedules(transfer(),('x',17),Fragment.world(vault_capacity=1))
        self.assertGreater(len(ms),1)
        for m in ms:
            self.assertEqual(m.result(),('ok',('ok',Outcome.success(17),Rights(),Authority())))
            self.assertEqual(m.world.vault_free,1)
            self.assertEqual(m.world.vault,(('x',1,None),))

    def test_failed_allocation_transfer(self):
        m=Machine(transfer(),('x',17)); self.assertEqual(m.run(),'complete')
        self.assertEqual(m.result()[1][1],Outcome.failure('denied'))
        self.assertEqual(m.world.vault,())

    def test_future_blocked_until_finish(self):
        m=Machine(ping(),(1,)); m.step('main'); m.step('main')
        self.assertEqual(m.ready(),('worker',))
        with self.assertRaisesRegex(DiagramError,'not enabled'): m.step('main')
        self.assertEqual(m.run(),'complete')

    def test_cancel_race_is_explicit(self):
        p=cancel_program(); ms=enumerate_schedules(p,(Permit('p'),))
        outcomes={m.result()[1][0] for m in ms}
        self.assertEqual(outcomes,{'ok','cancelled'})
        for m in ms: self.assertEqual(m.result()[1][1],Permit('p'))

    def test_failed_child_returns_resources(self):
        m=Machine(cancel_program(True),(Permit('p'),))
        m.step('main'); m.step('worker'); m.step('worker'); m.run()
        self.assertEqual(m.result(),('ok',('failed',Permit('p'))))

    def test_cancel_is_not_resource_destruction(self):
        p=cancel_program(); m=Machine(p,(Permit('p'),))
        m.step('main'); m.step('main'); m.step('worker'); m.run()
        self.assertEqual(m.result(),('ok',('cancelled',Permit('p'))))

    def test_bounded_fifo_backpressure(self):
        parent=Task('p',(('a','Int'),('b','Int')),('Text','Int','Int'),(
            Spawn('w',(),'f'),Send('c',('a',)),Send('c',('b',)),Await('f',('s','x','y')),Finish(('s','x','y'))))
        child=Task('w',(),('Int','Int'),(Receive('c',('a',)),Receive('c',('b',)),Finish(('a','b'))))
        p=Program('p',(parent,child),(Channel('c','p','w',('Int',)),))
        m=Machine(p,(12,34)); m.step('p'); m.step('p')
        self.assertEqual(m.ready(),('w',)); self.assertEqual(m.snapshot()['queues']['c'],((12,),))
        m.run(); self.assertEqual(m.result(),('ok',('ok',12,34)))
        for m in enumerate_schedules(p,(12,34)): self.assertEqual(m.result(),('ok',('ok',12,34)))

    def test_deadlock_detected_not_claimed_free(self):
        parent=Task('p',(),('Text',),(Spawn('w',(),'f'),Await('f',('s',)),Finish(('s',))))
        child=Task('w',(),(),(Receive('c',()),Finish(())))
        p=Program('p',(parent,child),(Channel('c','p','w',()),))
        m=Machine(p); self.assertEqual(m.run(),'deadlock')
        with self.assertRaisesRegex(DiagramError,'not complete'): m.result()

    def test_stranded_messages_reported(self):
        parent=Task('p',(('x','Permit'),),('Text',),(Spawn('w',(),'f'),Send('c',('x',)),Await('f',('s',)),Finish(('s',))))
        child=Task('w',(),(),(Finish(()),))
        p=Program('p',(parent,child),(Channel('c','p','w',('Permit',)),))
        m=Machine(p,(Permit('p'),)); self.assertEqual(m.run(),'stranded')
        self.assertEqual(m.snapshot()['queues']['c'],((Permit('p'),),))
        with self.assertRaises(DiagramError): m.result()

    def test_step_budget_and_snapshot_detachment(self):
        m=Machine(ping(),(3,)); self.assertEqual(m.run(max_steps=1),'running')
        s=m.snapshot(); s['tasks']['main']['registers'].clear(); self.assertEqual(m.run(),'complete')
        self.assertEqual(m.result()[1][-1],4)

    def test_conflicting_shared_state_schedules_not_equated(self):
        parent=Task('p',(('c','Cell'),),('Text','Outcome','Outcome'),(
            Op('copy',('c',),('a','b')),Spawn('w',('b',),'f'),Op('const',(),('n',),1),
            Op('put_cell',('a','n'),('r',)),Await('f',('s','r2')),Finish(('s','r','r2'))))
        child=Task('w',(('c','Cell'),),('Outcome',),(Op('const',(),('n',),2),Op('put_cell',('c','n'),('r',)),Finish(('r',))))
        from effects import Cell
        p=Program('p',(parent,child)); ms=enumerate_schedules(p,(Cell('x'),),Fragment.world({'x':0},1))
        self.assertEqual({dict(m.world.cells)['x'] for m in ms},{1,2})
        for m in ms:
            writes=[e for e in m.history if e.effect.writes]
            self.assertIn(writes[0].id,writes[1].dependencies)


class TaskRollback(unittest.TestCase):
    def test_send_receive_undo(self):
        m=Machine(ping(),(10,)); m.run(); event=next(e for e in m.history if e.kind=='Send')
        with self.assertRaisesRegex(DiagramError,'dependents'): m.undo(event.id)
        undone=m.undo(event.id,True); self.assertIn(event.id,undone)
        self.assertEqual([e.kind for e in m.history],['Spawn','Op']); m.run()
        self.assertEqual(m.result(),('ok',('ok',11)))

    def test_every_event_on_every_permission_schedule(self):
        p=transfer(); inputs=('x',7); w=Fragment.world(vault_capacity=1)
        for finished in enumerate_schedules(p,inputs,w):
            for event in finished.history:
                m=Machine(p,inputs,w)
                for e in finished.history: m.step(e.task)
                m.undo(event.id,True); self.assertEqual(m.run(),'complete')
                self.assertEqual(m.result(),finished.result()); self.assertEqual(m.world,finished.world)

    def test_unrelated_child_remains_executed(self):
        parent=Task('p',(),('Text','Int','Text','Int'),(Spawn('a',(),'fa'),Spawn('b',(),'fb'),
                    Await('fa',('sa','x')),Await('fb',('sb','y')),Finish(('sa','x','sb','y'))))
        a=Task('a',(),('Int',),(Op('const',(),('x',),7),Finish(('x',))))
        b=Task('b',(),('Int',),(Op('const',(),('y',),8),Finish(('y',))))
        m=Machine(Program('p',(parent,a,b))); m.run(); old=m.history
        target=next(e for e in old if e.task=='a' and e.kind=='Op')
        preserved=[e for e in old if e.task=='b']; m.undo(target.id,True)
        for e in preserved: self.assertIn(e,m.history)
        m.run(); self.assertEqual(m.result(),('ok',('ok',7,'ok',8)))
        self.assertGreater(max(e.id for e in m.history),max(e.id for e in old))

    def test_cancel_undo_allows_normal_completion(self):
        m=Machine(cancel_program(),(Permit('p'),)); m.step('main'); cancel=m.step('main'); m.step('worker'); m.run()
        m.undo(cancel.id,True); m.step('worker'); m.step('worker'); m.run()
        self.assertEqual(m.result()[1],('ok',Permit('p')))

    def test_undo_stranded_send_recovers_resource(self):
        p=Program('p',(Task('p',(('x','Permit'),),('Text',),(Spawn('w',(),'f'),Send('c',('x',)),Await('f',('s',)),Finish(('s',)))),
                       Task('w',(),(),(Finish(()),))),(Channel('c','p','w',('Permit',)),))
        m=Machine(p,(Permit('p'),)); m.run(); target=next(e for e in m.history if e.kind=='Send'); m.undo(target.id,True)
        self.assertEqual(m.snapshot()['tasks']['p']['registers']['x'],Permit('p'))
        self.assertEqual(m.snapshot()['queues']['c'],())


class TaskIntegration(unittest.TestCase):
    def test_lowered_pure_diagram(self):
        from syntax import compile_source
        from core import Machine as GraphMachine
        d=compile_source((ROOT/'examples/demo.cat').read_text())['independent']
        t=task_from_diagram(d,'root'); m=Machine(Program('root',(t,)),(4,'hello'))
        m.run(); self.assertEqual(m.result(),('ok',GraphMachine(d,(4,'hello')).run()))

    def test_lowered_resource_diagram(self):
        from syntax import compile_source
        from core import Machine as GraphMachine
        d=compile_source((ROOT/'examples/permissions.cat').read_text())['roundtrip']
        t=task_from_diagram(d,'root'); w=Fragment.world(vault_capacity=1)
        m=Machine(Program('root',(t,)),(8,),w); g=GraphMachine(d,(8,),w)
        m.run(); self.assertEqual(m.result(),('ok',g.run())); self.assertEqual(m.world,g.world)

    def test_nested_structured_tasks(self):
        grand=Task('g',(('x','Permit'),),('Permit',),(Finish(('x',)),))
        child=Task('c',(('x','Permit'),),('Text','Permit'),(Spawn('g',('x',),'f'),Await('f',('s','p')),Finish(('s','p'))))
        parent=Task('p',(('x','Permit'),),('Text','Text','Permit'),(Spawn('c',('x',),'f'),Await('f',('s','s2','p')),Finish(('s','s2','p'))))
        m=Machine(Program('p',(parent,child,grand)),(Permit('q'),)); m.run()
        self.assertEqual(m.result(),('ok',('ok','ok',Permit('q'))))
        self.assertEqual(m.snapshot()['tasks']['g']['status'],'joined')

    def test_exhaustive_search_and_bound(self):
        p=cancel_program(); args=(Permit('p'),)
        full=explore(p,args,limit=1000)
        self.assertTrue(full['exhaustive']); self.assertEqual(len(full['outcomes']),2)
        self.assertEqual(full['terminal_schedules'],len(enumerate_schedules(p,args)))
        self.assertEqual({g['observation'][1][1][0] for g in full['outcomes']},{'ok','cancelled'})
        partial=explore(p,args,limit=2)
        self.assertFalse(partial['exhaustive']); self.assertEqual(partial['prefixes'],2)
        self.assertGreater(partial['pending_prefixes'],0)
        for g in full['outcomes']:
            m=Machine(p,args)
            for name in g['witness']: m.step(name)
            self.assertEqual(m.result(),g['observation'][1])

    def test_independent_step_certificates(self):
        p=transfer(); args=('x',17); w=Fragment.world(vault_capacity=1)
        prefixes={()}; count=0
        while prefixes:
            prefix=prefixes.pop(); m=Machine(p,args,w)
            for name in prefix: m.step(name)
            ready=m.ready()
            for i,a in enumerate(ready):
                for b in ready[i+1:]:
                    if m.independence(a,b):
                        count+=1; self.assertTrue(m.check_diamond(a,b))
            prefixes.update(prefix+(name,) for name in ready)
        self.assertGreater(count,0)

    def test_cancellation_is_not_independent(self):
        m=Machine(cancel_program(),(Permit('p'),)); m.step('main')
        self.assertFalse(m.independence('main','worker'))
        with self.assertRaisesRegex(DiagramError,'not certified'): m.check_diamond('main','worker')

    def test_channel_transitions_conservatively_ordered(self):
        parent=Task('p',(('a','Int'),('b','Int')),('Text','Int','Int'),(
            Spawn('w',(),'f'),Send('c',('a',)),Send('c',('b',)),Await('f',('s','x','y')),Finish(('s','x','y'))))
        child=Task('w',(),('Int','Int'),(Receive('c',('a',)),Receive('c',('b',)),Finish(('a','b'))))
        m=Machine(Program('p',(parent,child),(Channel('c','p','w',('Int',),2),)),(1,2))
        m.step('p'); m.step('p'); self.assertEqual(m.ready(),('p','w'))
        self.assertFalse(m.independence('p','w'))

    def test_actual_shared_effect_independence(self):
        from effects import Cell
        p=Task('p',(('a','Cell'),('b','Cell')),('Text','Outcome','Outcome'),(
            Spawn('w',('b',),'f'),Op('const',(),('n',),1),Op('put_cell',('a','n'),('r',)),Await('f',('s','r2')),Finish(('s','r','r2'))))
        c=Task('w',(('c','Cell'),),('Outcome',),(Op('const',(),('n',),2),Op('put_cell',('c','n'),('r',)),Finish(('r',))))
        world=Fragment.world({'x':0,'y':0},2)
        for key in ('x','y'):
            m=Machine(Program('p',(p,c)),(Cell('x'),Cell(key)),world)
            m.step('p'); m.step('p'); m.step('w')
            self.assertEqual(m.independence('p','w'),key=='y')
            if key=='y': self.assertTrue(m.check_diamond('p','w'))


class ReplayAudit(unittest.TestCase):
    def test_replay_every_cancellation_and_conflicting_write_history(self):
        from effects import Cell
        parent=Task('p',(('c','Cell'),),('Text','Outcome','Outcome'),(
            Op('copy',('c',),('a','b')),Spawn('w',('b',),'f'),Op('const',(),('n',),1),
            Op('put_cell',('a','n'),('r',)),Await('f',('s','r2')),Finish(('s','r','r2'))))
        child=Task('w',(('c','Cell'),),('Outcome',),(Op('const',(),('n',),2),Op('put_cell',('c','n'),('r',)),Finish(('r',))))
        cases=[(cancel_program(),(Permit('p'),),Fragment.world()),
               (Program('p',(parent,child)),(Cell('x'),),Fragment.world({'x':0},1))]
        for program,inputs,world in cases:
            for finished in enumerate_schedules(program,inputs,world):
                for target in finished.history:
                    m=Machine(program,inputs,world)
                    for e in finished.history: m.step(e.task)
                    removed=set(m.undo(target.id,True))
                    self.assertEqual(m.history,tuple(e for e in finished.history if e.id not in removed))
                    # Replay precisely the omitted transitions, not a new arbitrary schedule.
                    for e in finished.history:
                        if e.id in removed: m.step(e.task)
                    self.assertEqual(m.result(),finished.result()); self.assertEqual(m.world,finished.world)


class TaskSource(unittest.TestCase):
    def test_examples(self):
        data=json.loads((ROOT/'examples/tasks.json').read_text()); p=from_json(data)
        m=Machine(p,('x',7),Fragment.world(vault_capacity=1)); self.assertEqual(m.run(),'complete')
        self.assertEqual(m.result()[1][1],Outcome.success(7))

    def test_malformed_source(self):
        data=json.loads((ROOT/'examples/tasks.json').read_text())
        for change in ('extra','badkind','badargs','duplicate'):
            d=copy.deepcopy(data)
            if change=='extra': d['tasks'][0]['body'][0]['extra']=1
            elif change=='badkind': d['tasks'][0]['body'][0]['kind']=[]
            elif change=='badargs': d['tasks'][0]['body'][0]['args']='x'
            else: d['tasks'].append(d['tasks'][0])
            with self.subTest(change=change),self.assertRaises(DiagramError): from_json(d)

    def test_cli(self):
        p=subprocess.run([sys.executable,'catlang.py','tasks','examples/tasks.json','--args','["x",7]',
                          '--world','{"cells":{},"capacity":0,"vault_capacity":1}'],cwd=ROOT,capture_output=True,text=True)
        self.assertEqual(p.returncode,0,p.stderr); d=json.loads(p.stdout)
        self.assertEqual(d['status'],'complete'); self.assertEqual(d['result'][1][1]['value'],7)


if __name__=='__main__': unittest.main()
