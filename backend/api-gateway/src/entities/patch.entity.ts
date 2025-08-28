import { Entity, Column, PrimaryGeneratedColumn, CreateDateColumn, ManyToOne, JoinColumn } from 'typeorm';
import { Snapshot } from './snapshot.entity';
import { Codemod } from './codemod.entity';

@Entity('patches')
export class Patch {
    @PrimaryGeneratedColumn('uuid')
    id: string;

    @Column({ name: 'snapshot_id', type: 'uuid' })
    snapshotId: string;

    @Column({ name: 'codemod_id', type: 'uuid', nullable: true })
    codemodId: string;

    @Column({ type: 'text' })
    file: string;

    @Column({ type: 'text' })
    diff: string;

    @Column({ type: 'text' })
    status: string;

    @Column({ type: 'text' })
    explanation: string;

    @CreateDateColumn({ name: 'created_at' })
    createdAt: Date;

    @ManyToOne(() => Snapshot, snapshot => snapshot.patches)
    @JoinColumn({ name: 'snapshot_id' })
    snapshot: Snapshot;

    @ManyToOne(() => Codemod, codemod => codemod.patches)
    @JoinColumn({ name: 'codemod_id' })
    codemod: Codemod;
}
