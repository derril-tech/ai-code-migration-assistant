import { Entity, Column, PrimaryGeneratedColumn, ManyToOne, JoinColumn } from 'typeorm';
import { Snapshot } from './snapshot.entity';

@Entity('dep_edges')
export class DepEdge {
    @PrimaryGeneratedColumn('uuid')
    id: string;

    @Column({ name: 'snapshot_id', type: 'uuid' })
    snapshotId: string;

    @Column({ type: 'text' })
    src: string;

    @Column({ type: 'text' })
    dst: string;

    @Column({ type: 'text' })
    kind: string;

    @Column({ type: 'numeric' })
    weight: number;

    @Column({ type: 'jsonb' })
    meta: Record<string, any>;

    @ManyToOne(() => Snapshot, snapshot => snapshot.depEdges)
    @JoinColumn({ name: 'snapshot_id' })
    snapshot: Snapshot;
}
