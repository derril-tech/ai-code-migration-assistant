import { Entity, Column, PrimaryGeneratedColumn, ManyToOne, JoinColumn } from 'typeorm';
import { Snapshot } from './snapshot.entity';

@Entity('modules')
export class Module {
    @PrimaryGeneratedColumn('uuid')
    id: string;

    @Column({ name: 'snapshot_id', type: 'uuid' })
    snapshotId: string;

    @Column({ type: 'text' })
    path: string;

    @Column({ type: 'text' })
    lang: string;

    @Column({ type: 'text' })
    framework: string;

    @Column({ type: 'integer' })
    lines: number;

    @Column({ type: 'jsonb' })
    meta: Record<string, any>;

    @ManyToOne(() => Snapshot, snapshot => snapshot.modules)
    @JoinColumn({ name: 'snapshot_id' })
    snapshot: Snapshot;
}
