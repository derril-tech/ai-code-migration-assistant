import { Entity, Column, PrimaryGeneratedColumn, ManyToOne, JoinColumn } from 'typeorm';
import { Snapshot } from './snapshot.entity';

@Entity('risk_flags')
export class RiskFlag {
    @PrimaryGeneratedColumn('uuid')
    id: string;

    @Column({ name: 'snapshot_id', type: 'uuid' })
    snapshotId: string;

    @Column({ type: 'text' })
    file: string;

    @Column({ type: 'text' })
    kind: string;

    @Column({ type: 'text' })
    detail: string;

    @Column({ type: 'text' })
    severity: string;

    @Column({ type: 'jsonb' })
    meta: Record<string, any>;

    @ManyToOne(() => Snapshot, snapshot => snapshot.riskFlags)
    @JoinColumn({ name: 'snapshot_id' })
    snapshot: Snapshot;
}
